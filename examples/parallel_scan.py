from magma_converter.database import DatabaseConverter
from obspy.clients.filesystem.sds import Client
import concurrent.futures
import numpy as np
import time
from datetime import timedelta

start_date = "2025-07-16"
end_date = "2025-08-23"

def write_chunk_to_db(nslcs):
    index, _nslcs, sds_dir = nslcs

    start_time = time.time()

    for nslc in _nslcs:
        network, station, location, channel = nslc

        if 'M' in channel:
            continue
        if 'S' in channel:
            continue

        DatabaseConverter.rescan(
            sds_directory=sds_dir,
            station=station,
            channel=channel,
            start_date=start_date,
            end_date=end_date,
        )

    execution_time = time.time() - start_time

    return {
        'chunk_index': index,
        'rows_written': len(_nslcs),
        'execution_time': execution_time
    }


def parallel_write_to_sqlite(sds_dir, nslc_list, num_workers=8, chunk_size=8):

    writing_start = time.time()
    total_rows = len(nslc_list)

    chunks = np.array_split(nslc_list, max(1, total_rows // chunk_size))
    chunk_info = [(i, chunk, sds_dir) for i, chunk in enumerate(chunks)]

    rows_written = 0
    chunk_stats = []

    with concurrent.futures.ProcessPoolExecutor(max_workers=num_workers) as executor:
        for result in executor.map(write_chunk_to_db, chunk_info):
            rows_written += result['rows_written']
            chunk_stats.append(result)
            print(f"Chunk {result['chunk_index']+1}/{len(chunks)} completed: {result['rows_written']} rows in {result['execution_time']:.2f} seconds")
            print(f"Progress: {rows_written}/{total_rows} rows written ({rows_written/total_rows*100:.1f}%)")

    writing_time = time.time() - writing_start

    # Calculate performance metrics
    _performance = {
        'total_rows': total_rows,
        'rows_written': rows_written,
        'writing_time': writing_time,
        'rows_per_second': rows_written / writing_time if writing_time > 0 else 0,
        'chunk_stats': chunk_stats,
        'num_workers': num_workers,
        'chunk_size': chunk_size
    }

    return _performance


def print_performance_report(performance):
    """Print a detailed performance report."""
    print("\n" + "=" * 60)
    print(f"PERFORMANCE REPORT")
    print("=" * 60)
    print(f"Total rows processed:     {performance['total_rows']}")
    print(f"Total rows written:       {performance['rows_written']}")
    print(f"Number of workers:        {performance['num_workers']}")
    print(f"Chunk size:               {performance['chunk_size']}")
    print("-" * 60)
    print(f"Writing time:             {performance['writing_time']:.2f} seconds")
    print(f"                          {timedelta(seconds=performance['writing_time'])}")
    print("-" * 60)
    print(f"Overall throughput:       {performance['rows_per_second']:.2f} rows/second")

    if performance['chunk_stats']:
        print("\nChunk Performance:")
        print("-" * 60)
        print(f"{'Chunk #':<10}{'Rows':<10}{'Time (s)':<15}{'Speed (rows/s)':<15}")
        for stat in sorted(performance['chunk_stats'], key=lambda x: x['chunk_index']):
            chunk_idx = stat['chunk_index'] + 1
            rows = stat['rows_written']
            exec_time = stat['execution_time']
            speed = rows / exec_time if exec_time > 0 else 0
            print(f"{chunk_idx:<10}{rows:<10}{exec_time:<15.2f}{speed:<15.2f}")

    print("=" * 60)


if __name__ == '__main__':
    clients = [
        'Z:\\SDS_WB',
        'X:\\SDS_WT',
    ]

    for _client in clients:

        client = Client(_client)

        print('Get all nslc list...')
        _nslc_list = client.get_all_nslc()

        print("\nWriting data to SQLite using 10 cores...")
        __performance = parallel_write_to_sqlite(
            _client,
            _nslc_list,
            num_workers=12,  # Adjust based on your CPU cores
            chunk_size=4  # Adjust based on your memory constraints
        )

        print_performance_report(__performance)
