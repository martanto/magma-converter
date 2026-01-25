import datetime
import os
import time
from functools import wraps
from typing import Any, Callable, List, Self

import numpy as np
import pandas as pd
from magma_database import Sds, Station, Volcano
from magma_database.database import db
from obspy import Stream, Trace, read
from obspy.clients.filesystem.sds import Client
from tqdm.notebook import tqdm


def retry_on_db_error(attempts: int = 10, delay: int = 30) -> Callable:
    """Decorator to retry database operations on failure.

    Args:
        attempts: Maximum number of retry attempts
        delay: Delay in seconds between retries

    Returns:
        Decorator function
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if attempt == attempts - 1:
                        raise ValueError(
                            f"Failed to connect to database after {attempts} attempts."
                        ) from e
                    print(
                        f"Failed to connect to database. Attempt {attempt + 1}/{attempts}. "
                        f"Retry in {delay}s."
                    )
                    time.sleep(delay)
            return None
        return wrapper
    return decorator


class DatabaseConverter:
    def __init__(self, sds_results: List[dict[str, Any]]):
        """
        sds_results: SDS success results
            examples:
            {'nslc': 'VG.INFR.00.EHZ',
              'date': '2018-01-01',
              'start_time': '2018-01-01 00:00:00',
              'end_time': '2018-01-01 23:59:59',
              'sampling_rate': 100.0,
              'completeness': 99.99770833333334,
              'file_location': 'L:\\converted\\SDS\\2018\\VG\\INFR\\EHZ.D\\VG.INFR.00.EHZ.D.2018.001',
              'file_size': 1024, # In byte
              }

        Args:
            sds_results: SDS success results. Can be accessed through SDS `results` property
        """
        self.sds_results = sds_results
        self.station_ids: List[int] = []
        self.sds_ids: List[int] = []

    @staticmethod
    def check_tables():
        db.connect(reuse_if_open=True)
        db.create_tables([Station, Sds, Volcano])
        if Volcano.select().count() == 0:
            Volcano.fill_database()
        db.close()

    @staticmethod
    def _build_file_path(
        sds_directory: str,
        network: str,
        station: str,
        location: str,
        channel: str,
        year: str,
        julian_day: str,
    ) -> tuple[str, str]:
        """Build SDS file path and relative path.

        Args:
            sds_directory: Root SDS directory
            network: Network code
            station: Station code
            location: Location code
            channel: Channel code
            year: Year string
            julian_day: Julian day string

        Returns:
            Tuple of (file_location, relative_path)
        """
        filename = f"{network}.{station}.{location}.{channel}.D.{year}.{julian_day}"
        relative_path = os.path.join(year, network, station, f"{channel}.D", filename)
        file_location = os.path.join(sds_directory, relative_path)
        return file_location, relative_path

    @staticmethod
    def _read_sds_file(
        file_location: str, quick_scan: bool = False, verbose: bool = False
    ) -> Stream | None:
        """Read SDS file and return stream.

        Args:
            file_location: Full path to SDS file
            quick_scan: If True, read header only
            verbose: Print verbose output

        Returns:
            Stream object or None if read fails
        """
        try:
            stream = read(file_location, headonly=quick_scan)
            if not quick_scan and len(stream) > 1:
                stream = stream.merge(fill_value=0)
            return stream
        except Exception as e:
            if verbose:
                print(f"{e} : {file_location}")
            return None

    @staticmethod
    def _calculate_completeness(
        stream: Stream, quick_scan: bool = False
    ) -> tuple[Trace, float]:
        """Calculate data completeness percentage.

        Args:
            stream: ObsPy Stream object
            quick_scan: If True, count all samples; if False, count non-zero samples

        Returns:
            Tuple of (trace, completeness_percentage)
        """
        trace = stream[0]
        total_sample_per_day = trace.stats.sampling_rate * 60 * 60 * 24

        if quick_scan:
            npts = sum(_tr.stats.npts for _tr in stream)
        else:
            npts = np.count_nonzero(trace.data)

        completeness = (npts / total_sample_per_day) * 100
        return trace, completeness

    @staticmethod
    def _validate_completeness(
        completeness: float,
        trace: Trace,
        file_location: str,
        verbose: bool = False,
    ) -> float:
        """Validate and fix completeness if it exceeds 100%.

        Args:
            completeness: Initial completeness percentage
            trace: Trace object
            file_location: Path to file for re-reading
            verbose: Print verbose output

        Returns:
            Validated completeness percentage
        """
        if completeness <= 100:
            return completeness

        if verbose:
            print(
                f"⚠️ {trace.id} :: Completeness is {completeness}%. Trying to fix it."
            )

        stream = read(file_location)
        stream = stream.merge(fill_value=0)
        trace = stream[0]
        total_sample_per_day = trace.stats.sampling_rate * 60 * 60 * 24
        new_completeness = (np.count_nonzero(trace.data) / total_sample_per_day) * 100

        if verbose:
            print(f"⚠️ {trace.id} :: New completeness: {new_completeness:.2f}%.")

        return new_completeness

    @staticmethod
    def _build_sds_dict(
        trace: Trace,
        date_str: str,
        completeness: float,
        file_location: str,
        relative_path: str,
    ) -> dict[str, Any]:
        """Build SDS result dictionary.

        Args:
            trace: Trace object
            date_str: Date string
            completeness: Completeness percentage
            file_location: Full file path
            relative_path: Relative file path

        Returns:
            Dictionary with SDS information
        """
        return {
            "nslc": trace.id,
            "date": date_str,
            "start_time": trace.stats.starttime.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": trace.stats.endtime.strftime("%Y-%m-%d %H:%M:%S"),
            "completeness": completeness,
            "sampling_rate": trace.stats.sampling_rate,
            "file_location": file_location,
            "relative_path": relative_path,
            "file_size": os.stat(file_location).st_size,
        }

    @staticmethod
    @retry_on_db_error(attempts=10, delay=30)
    def _save_to_database(sds: dict[str, Any]) -> int:
        """Save SDS record to database with retry logic.

        Args:
            sds: SDS dictionary to save

        Returns:
            Database record ID
        """
        return DatabaseConverter.update_sds(sds=sds)

    @staticmethod
    def rescan_all_stations(
        sds_directory: str,
        start_date: str,
        end_date: str,
        quick_scan: bool = False,
        verbose: bool = False,
    ) -> None:
        """Rescan all stations and update database.

        Args:
            sds_directory (str): SDS root directory
            start_date: Start date.
            end_date: End date.
            quick_scan (bool, optional): Scan data availability without validate zero data. Defaults to False.:
            verbose (bool, optional): Print verbose output. Defaults to False.

        Returns:
            None
        """
        client = Client(sds_root=sds_directory)

        if verbose is True:
            print(f"🏃‍♂️‍➡️ Getting all stations information from {sds_directory}.")

        nslc_list = client.get_all_nslc()

        if verbose is True:
            print(f"🏃‍♂️‍➡️ Starting rescan for {len(nslc_list)} stations.")

        for nslc in tqdm(nslc_list):
            network, station, location, channel = nslc
            if "M" in channel:
                if verbose is True:
                    print(f"🐕‍🦺 Skipping {nslc}")
                continue
            results = DatabaseConverter.rescan(
                sds_directory=sds_directory,
                station=station,
                channel=channel,
                start_date=start_date,
                end_date=end_date,
                quick_scan=quick_scan,
                verbose=verbose,
            )

        print(f"🏁 Done.")

    @staticmethod
    def rescan(
        sds_directory: str,
        station: str,
        channel: str,
        start_date: str,
        end_date: str,
        network: str = "VG",
        location: str = "00",
        quick_scan: bool = False,
        verbose: bool = False,
    ) -> List[dict[str, Any]]:
        """Rescan SDS directory and update database.

        Args:
            sds_directory (str): SDS directory.
            station (str): Station name.
            channel (str): Channel name.
            start_date (str): Start date.
            end_date (str): End date.
            network (str, optional): Network name.
            location (str, optional): Location name.
            quick_scan (bool, optional): Scan data availability without validate zero data. Defaults to False.
            verbose (bool, optional): Print detailed information. Default False.

        Returns:
            List[dict[str, Any]]

            Examples list of:
            -----------------
            {'nslc': 'VG.INFR.00.EHZ',
              'date': '2018-01-01',
              'start_time': '2018-01-01 00:00:00',
              'end_time': '2018-01-01 23:59:59',
              'sampling_rate': 100.0,
              'completeness': 99.99770833333334,
              'file_location': 'L:\\converted\\SDS\\2018\\VG\\INFR\\EHZ.D\\VG.INFR.00.EHZ.D.2018.001',
              'relative_path': '2018\\VG\\INFR\\EHZ.D\\VG.INFR.00.EHZ.D.2018.001',
              'file_size': 1024, # In byte
              }
        """
        sds_results: List[dict[str, Any]] = []
        dates: pd.DatetimeIndex = pd.date_range(start_date, end_date, freq="D")
        nslc: str = f"{network}.{station}.{location}.{channel}"

        # Initialize database and station
        DatabaseConverter.check_tables()
        station_dict = {
            "nslc": nslc,
            "network": network,
            "station": station,
            "channel": channel,
            "location": location,
        }
        station_id = DatabaseConverter.update_station(station=station_dict)

        if verbose:
            print(f"📌 Station {nslc} updated : id={station_id}")

        # Process each date
        for date_obj in dates:
            year = date_obj.strftime("%Y")
            julian_day = date_obj.strftime("%j")
            date_str = date_obj.strftime("%Y-%m-%d")

            # Build file path
            file_location, relative_path = DatabaseConverter._build_file_path(
                sds_directory, network, station, location, channel, year, julian_day
            )

            # Check if file exists
            if not os.path.exists(file_location):
                if verbose:
                    print(f"⛔ {date_str} :: {nslc} Not exists ➡️ {file_location}")
                continue

            # Read and process file
            stream = DatabaseConverter._read_sds_file(file_location, quick_scan, verbose)
            if stream is None:
                continue

            # Calculate completeness
            trace, completeness = DatabaseConverter._calculate_completeness(
                stream, quick_scan
            )

            # Validate completeness
            completeness = DatabaseConverter._validate_completeness(
                completeness, trace, file_location, verbose
            )

            # Build SDS dictionary
            sds_dict = DatabaseConverter._build_sds_dict(
                trace, date_str, completeness, file_location, relative_path
            )

            # Save to database with retry logic
            try:
                sds_dict["id"] = DatabaseConverter._save_to_database(sds_dict)
                sds_results.append(sds_dict)
                if verbose:
                    print(
                        f"✅ {date_str} :: {nslc} {completeness:.2f}% ➡️ {file_location}"
                    )
            except ValueError as e:
                print(f"❌ {e}")

        return sds_results

    @property
    def stations(self) -> List[dict[str, Any]]:
        """Extract unique stations from sds_results using pandas.

        Returns:
            List of unique station dictionaries
        """
        if not self.sds_results:
            return []

        # Convert to DataFrame for efficient processing
        df = pd.DataFrame(self.sds_results)

        # Get unique NSLCs
        unique_nslc = df[["nslc"]].drop_duplicates()

        # Split NSLC into components
        nslc_split = unique_nslc["nslc"].str.split(".", expand=True)
        nslc_split.columns = ["network", "station", "location", "channel"]

        # Combine with original NSLC
        stations_df = pd.concat([unique_nslc.reset_index(drop=True), nslc_split], axis=1)

        return stations_df.to_dict("records")

    @property
    def sds(self) -> List[dict[str, Any]]:
        """Map sds results to list of dict (collection) using pandas.

        Returns:
            List[dict[str, Any]]
        """
        if not self.sds_results:
            return []

        # Convert to DataFrame and select required columns
        df = pd.DataFrame(self.sds_results)
        columns = [
            "nslc",
            "date",
            "start_time",
            "end_time",
            "completeness",
            "sampling_rate",
            "file_location",
            "file_size",
        ]

        # Filter to only include existing columns
        available_columns = [col for col in columns if col in df.columns]

        return df[available_columns].to_dict("records")

    @staticmethod
    def update_station(station: dict[str, Any]) -> int:
        """Update stations table

        Args:
            station (dict[str, Any]): Station data

        Returns:
            int: id of the updated station
        """
        _station, created = Station.get_or_create(
            nslc=station["nslc"],
            defaults={
                "network": station["network"],
                "station": station["station"],
                "channel": station["channel"],
                "location": station["location"],
            },
        )

        station_id = _station.get_id()

        if created is True:
            return station_id

        _station.nslc = station["nslc"]
        _station.network = station["network"]
        _station.station = station["station"]
        _station.location = station["location"]
        _station.channel = station["channel"]
        _station.updated_at = datetime.datetime.now(tz=datetime.timezone.utc)
        _station.save()

        return station_id

    @staticmethod
    def update_sds(sds: dict[str, Any]) -> int:
        """Update sds table.

        Args:
            sds: SDS success results. Can be accessed through SDS `results` property

        Returns:
            int: id of sds model
        """
        _sds, created = Sds.get_or_create(
            nslc=sds["nslc"],
            date=sds["date"],
            defaults={
                "start_time": sds["start_time"],
                "end_time": sds["end_time"],
                "sampling_rate": sds["sampling_rate"],
                "completeness": sds["completeness"],
                "file_location": sds["file_location"],
                "relative_path": sds["relative_path"],
                "file_size": sds["file_size"],
                "updated_at": datetime.datetime.now(tz=datetime.timezone.utc),
            },
        )

        sds_id = _sds.get_id()

        if created is True:
            return sds_id

        _sds.nslc = sds["nslc"]
        _sds.date = sds["date"]
        _sds.start_time = sds["start_time"]
        _sds.end_time = sds["end_time"]
        _sds.completeness = sds["completeness"]
        _sds.sampling_rate = sds["sampling_rate"]
        _sds.file_location = sds["file_location"]
        _sds.file_size = sds["file_size"]
        _sds.updated_at = datetime.datetime.now(tz=datetime.timezone.utc)
        _sds.save()

        return sds_id

    def update(self) -> Self:
        """
        Bulk update:
        https://docs.peewee-orm.com/en/latest/peewee/querying.html#bulk-inserts

        Upsert:
        https://docs.peewee-orm.com/en/latest/peewee/querying.html#upsert

        Returns:
            Self
        """
        for station in self.stations:
            station_id: int = self.update_station(station)
            if station_id not in self.station_ids:
                self.station_ids.append(station_id)

        for sds in self.sds:
            sds_id: int = self.update_sds(sds)
            if sds_id not in self.sds_ids:
                self.sds_ids.append(sds_id)

        return self
