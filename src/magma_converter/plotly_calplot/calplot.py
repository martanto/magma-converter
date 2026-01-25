from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Optional, Union

import numpy as np
from pandas import DataFrame, Grouper, Series
from plotly import graph_objects as go
from plotly.subplots import make_subplots

from .layout_formatter import apply_general_colorscaling, showscale_of_heatmaps
from .single_year_calplot import year_calplot
from .utils import fill_empty_with_zeros, validate_date_column


@dataclass
class CalplotConfig:
    """Configuration for calendar plot appearance and behavior."""

    dark_theme: bool = False
    month_lines: bool = True
    month_lines_width: int = 1
    month_lines_color: str = "#9e9e9e"
    gap: int = 1
    years_title: bool = False
    colorscale: str = "greens"
    title: str = ""
    total_height: Union[int, None] = None
    space_between_plots: float = 0.08
    showscale: bool = False
    text: Optional[str] = None
    years_as_columns: bool = False
    cmap_min: Optional[float] = None
    cmap_max: Optional[float] = None
    start_month: int = 1
    end_month: int = 12
    date_fmt: str = "%Y-%m-%d"
    name: str = "y"


def _get_subplot_layout(**kwargs: Any) -> go.Layout:
    """
    Combines the default subplot layout with the customized parameters
    """
    dark_theme: bool = kwargs.pop("dark_theme", False)
    yaxis: Dict[str, Any] = kwargs.pop("yaxis", {})
    xaxis: Dict[str, Any] = kwargs.pop("xaxis", {})

    return go.Layout(
        **{
            "yaxis": {
                "showline": False,
                "showgrid": False,
                "zeroline": False,
                "tickmode": "array",
                "autorange": "reversed",
                **yaxis,
            },
            "xaxis": {
                "showline": False,
                "showgrid": False,
                "zeroline": False,
                "tickmode": "array",
                **xaxis,
            },
            "font": {"size": 10, "color": "#fff" if dark_theme else "#9e9e9e"},
            "plot_bgcolor": "#333" if dark_theme else "#fff",
            "paper_bgcolor": "#333" if dark_theme else None,
            "margin": {"t": 20, "b": 20},
            "showlegend": False,
            **kwargs,
        }
    )


def calplot(
    data: DataFrame,
    x: str,
    y: str,
    config: Optional[CalplotConfig] = None,
    # Legacy parameters for backward compatibility
    name: str = None,
    dark_theme: bool = None,
    month_lines_width: int = None,
    month_lines_color: str = None,
    gap: int = None,
    years_title: bool = None,
    colorscale: str = None,
    title: str = None,
    month_lines: bool = None,
    total_height: Union[int, None] = None,
    space_between_plots: float = None,
    showscale: bool = None,
    text: Optional[str] = None,
    years_as_columns: bool = None,
    cmap_min: Optional[float] = None,
    cmap_max: Optional[float] = None,
    start_month: int = None,
    end_month: int = None,
    date_fmt: str = None,
) -> go.Figure:
    """
    Yearly Calendar Heatmap

    Parameters
    ----------
    data : DataFrame
        Must contain at least one date like column and
        one value column for displaying in the plot

    x : str
        The name of the date like column in data

    y : str
        The name of the value column in data

    config : CalplotConfig = None
        Configuration object for plot appearance. If None, individual parameters
        will be used to create a config object.

    Legacy parameters (for backward compatibility):
        All individual parameters are supported for backward compatibility.
        If config is provided, it takes precedence over individual parameters.
    """
    # Create config from individual parameters if not provided
    if config is None:
        config = CalplotConfig(
            name=name if name is not None else "y",
            dark_theme=dark_theme if dark_theme is not None else False,
            month_lines_width=month_lines_width if month_lines_width is not None else 1,
            month_lines_color=month_lines_color if month_lines_color is not None else "#9e9e9e",
            gap=gap if gap is not None else 1,
            years_title=years_title if years_title is not None else False,
            colorscale=colorscale if colorscale is not None else "greens",
            title=title if title is not None else "",
            month_lines=month_lines if month_lines is not None else True,
            total_height=total_height,
            space_between_plots=space_between_plots if space_between_plots is not None else 0.08,
            showscale=showscale if showscale is not None else False,
            text=text,
            years_as_columns=years_as_columns if years_as_columns is not None else False,
            cmap_min=cmap_min,
            cmap_max=cmap_max,
            start_month=start_month if start_month is not None else 1,
            end_month=end_month if end_month is not None else 12,
            date_fmt=date_fmt if date_fmt is not None else "%Y-%m-%d",
        )

    data[x] = validate_date_column(data[x], config.date_fmt)
    unique_years = data[x].dt.year.unique()
    unique_years_amount = len(unique_years)
    if config.years_title:
        subplot_titles = unique_years.astype(str)
    else:
        subplot_titles = None

    # single row calplot logic
    if config.years_as_columns:
        rows = 1
        cols = unique_years_amount
    else:
        rows = unique_years_amount
        cols = 1

    # if single row calplot, the height can be constant
    if config.total_height is None:
        if config.years_as_columns:
            config.total_height = 150
        else:
            config.total_height = 150 * unique_years_amount

    fig = make_subplots(
        rows=rows,
        cols=cols,
        subplot_titles=subplot_titles,
        vertical_spacing=config.space_between_plots,
    )

    # getting cmap_min and cmap_max
    if config.cmap_min is None:
        config.cmap_min = data[y].min()

    if config.cmap_max is None:
        config.cmap_max = data[y].max()

    data = data[
        data[x].dt.month.isin(np.arange(config.start_month, config.end_month + 1, 1).tolist())
    ]

    for i, year in enumerate(unique_years):
        selected_year_data = data.loc[data[x].dt.year == year]
        selected_year_data = fill_empty_with_zeros(
            selected_year_data, x, year, config.start_month, config.end_month
        )

        year_calplot(
            selected_year_data,
            x,
            y,
            name=config.name,
            month_lines=config.month_lines,
            month_lines_width=config.month_lines_width,
            month_lines_color=config.month_lines_color,
            colorscale=config.colorscale,
            year=year,
            fig=fig,
            dark_theme=config.dark_theme,
            gap=config.gap,
            title=config.title,
            row=i,
            total_height=config.total_height,
            text=None if config.text is None else selected_year_data[config.text].tolist(),
            text_name=config.text,
            years_as_columns=config.years_as_columns,
            start_month=config.start_month,
            end_month=config.end_month,
        )

    fig = apply_general_colorscaling(fig, config.cmap_min, config.cmap_max)
    if config.showscale:
        fig = showscale_of_heatmaps(fig)

    return fig


def month_calplot(
    data: DataFrame = None,
    x: str = "x",
    y: str = "y",
    name: str = "y",
    dark_theme: bool = False,
    gap: int = 2,
    colorscale: str = "greens",
    title: str = "",
    year_height: int = 30,
    total_height: Union[int, None] = None,
    showscale: bool = False,
    date_fmt: str = "%Y-%m-%d",
) -> go.Figure:
    """
    Yearly Calendar Heatmap by months (12 cols per row)

    Parameters
    ----------
    data : DataFrame | None
        Must contain at least one date like column and
        one value column for displaying in the plot. If data is None, x and y will
        be used

    x : str | Iterable
        The name of the date like column in data or the column if data is None

    y : str | Iterable
        The name of the value column in data or the column if data is None

    dark_theme : bool = False
        Option for creating a dark themed plot

    gap : int = 2
        controls the gap bewteen monthly squares

    colorscale : str = "greens"
        controls the colorscale for the calendar, works
        with all the standard Plotly Colorscales and also
        supports custom colorscales made by the user

    title : str = ""
        title of the plot

    year_height: int = 30
        the height per year to be used if total_height is None

    total_height : int = None
        if provided a value, will force the plot to have a specific
        height, otherwise the total height will be calculated
        according to the amount of years in data

    showscale : bool = False
        wether to show the scale of the data

    date_fmt : str = "%Y-%m-%d"
        date format for the date column in data, defaults to "%Y-%m-%d"
        If the date column is already in datetime format, this parameter
        will be ignored.
    """
    if data is None:
        if not isinstance(x, Series):
            x = Series(x, dtype="datetime64[ns]", name="x")

        if not isinstance(y, Series):
            y = Series(y, dtype="float64", name="y")

        data = DataFrame({x.name: x, y.name: y})

        x = x.name
        y = y.name

    data[x] = validate_date_column(data[x], date_fmt)

    gData = data.set_index(x)[y].groupby(Grouper(freq="M")).sum()
    unique_years = gData.index.year.unique()
    unique_years_amount = len(unique_years)

    if total_height is None:
        total_height = 20 + max(10, year_height * unique_years_amount)

    layout = _get_subplot_layout(
        dark_theme=dark_theme,
        height=total_height,
        title=title,
        yaxis={
            "tickvals": unique_years,
        },
        xaxis={
            "tickvals": list(range(1, 13)),
            "ticktext": [date(1900, i, 1).strftime("%b") for i in range(1, 13)],
            "tickangle": 45,
        },
    )

    # hovertext = _gen_hoverText(gData.index.month, gData.index.year, gData)
    hovertext = gData.apply(lambda x: f"{x:.0f}")

    cplt = go.Heatmap(
        x=gData.index.month,
        y=gData.index.year,
        z=gData,
        name=title,
        showscale=showscale,
        xgap=gap,
        ygap=gap,
        colorscale=colorscale,
        hoverinfo="text",
        text=hovertext,
    )

    fig = go.Figure(data=cplt, layout=layout)

    return fig
