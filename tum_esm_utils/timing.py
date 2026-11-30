"""Functions used for timing or time calculations.

Implements: `date_range`, `ensure_section_duration`, `set_alarm`,
`clear_alarm`, `wait_for_condition`, `ExponentialBackoff`"""

import contextlib
import datetime
import math
import os
import re
import signal
import time
from collections.abc import Callable, Generator
from typing import Any, Literal

import pytz


def date_range(
    from_date: datetime.date,
    to_date: datetime.date,
) -> list[datetime.date]:
    """Returns a list of dates between from_date and to_date (inclusive)."""
    delta = to_date - from_date
    assert delta.days >= 0, "from_date must be before to_date"
    return [from_date + datetime.timedelta(days=i) for i in range(delta.days + 1)]


def time_range(
    from_time: datetime.time,
    to_time: datetime.time,
    time_step: datetime.timedelta,
) -> list[datetime.time]:
    """Returns a list of times between from_time and to_time (inclusive)."""
    # timedeltas only possible on dates
    assert from_time <= to_time, "from_time must be less equal to_time"
    _d = datetime.date(2000, 1, 1)
    _datetimes = [datetime.datetime.combine(_d, from_time)]
    while True:
        next_dt = _datetimes[-1] + time_step
        if next_dt.date() > _d:
            break
        if next_dt.time() > to_time:
            break
        _datetimes.append(next_dt)
    return [d.time() for d in _datetimes]


def datetime_range(
    from_dt: datetime.datetime,
    to_dt: datetime.datetime,
    time_step: datetime.timedelta,
) -> list[datetime.datetime]:
    """Returns a list of datetimes between from_dt and to_dt (inclusive)."""
    assert from_dt.tzinfo == to_dt.tzinfo, "from_dt and to_dt must have the same tzinfo"
    assert from_dt <= to_dt, "from_dt must be less equal to_dt"
    _datetimes = [from_dt]
    while True:
        next_dt = _datetimes[-1] + time_step
        if next_dt > to_dt:
            break
        _datetimes.append(next_dt)
    return _datetimes


@contextlib.contextmanager
def ensure_section_duration(duration: float) -> Generator[None, None, None]:
    """Make sure that the duration of the section is at least the given duration.

    Usage example - do one measurement every 6 seconds:

    ```python
    with ensure_section_duration(6):
        do_measurement()
    ```
    """

    start_time = time.time()
    yield
    remaining_loop_time = start_time + duration - time.time()
    if remaining_loop_time > 0:
        time.sleep(remaining_loop_time)


def set_alarm(timeout: int, label: str) -> None:
    """Set an alarm that will raise a `TimeoutError` after
    `timeout` seconds. The message will be formatted as
    `{label} took too long (timed out after {timeout} seconds)`.

    Requires a POSIX system and must be called from the main thread."""

    if os.name != "posix":
        raise OSError("set_alarm is only supported on Unix systems")

    def alarm_handler(*args: Any) -> None:
        raise TimeoutError(f"{label} took too long (timed out after {timeout} seconds)")

    signal.signal(signal.SIGALRM, alarm_handler)  # type: ignore
    signal.alarm(timeout)  # type: ignore


def clear_alarm() -> None:
    """Clear the alarm set by `set_alarm`. Available on POSIX systems only."""

    if os.name != "posix":
        raise OSError("clear_alarm is only supported on Unix systems")

    signal.alarm(0)  # type: ignore


def parse_timezone_string(
    timezone_string: str,
    dt: datetime.datetime | None = None,
) -> float:
    """Parse a timezone string and return the offset in hours.

    Why does this function exist? The `strptime` function cannot parse strings
    other than "±HHMM". This function can also parse strings in the format "±H"
    ("+2", "-3", "+5.5"), and "±HH:MM".

    Examples:

    ```python
    parse_timezone_string("GMT")        # returns 0
    parse_timezone_string("GMT+2")      # returns 2
    parse_timezone_string("UTC+2.0")    # returns 2
    parse_timezone_string("UTC-02:00")  # returns -2
    ```

    You are required to pass a datetime object in case the utc offset for the
    passed timezone is not constant - e.g. for "Europe/Berlin"."""

    offset: float = 0
    zone_string: str

    # parse the offset string
    number_of_offset_signs = timezone_string.count("+") + timezone_string.count("-")
    if number_of_offset_signs == 0:
        zone_string = timezone_string
    elif number_of_offset_signs == 1:
        s2 = timezone_string.split("+") if "+" in timezone_string else timezone_string.split("-")
        assert len(s2) == 2
        zone_string = s2[0]
        offset_string = s2[1]

        # parse the offset string
        if re.match(r"^\d{1,2}(\.\d{1})?$", offset_string):
            offset = float(offset_string)
        elif re.match(r"^\d{2}:\d{2}$", offset_string):
            offset = float(offset_string.split(":")[0]) + float(offset_string.split(":")[1]) / 60
        elif re.match(r"^\d{4}$", offset_string):
            offset = float(offset_string[:2]) + float(offset_string[2:]) / 60
        else:
            raise ValueError(f'Invalid offset string: "{offset_string}"')
        if "-" in timezone_string:
            offset = -offset
    else:
        raise ValueError(f'Invalid timezone string: "{timezone_string}"')

    # parse the time zone string
    try:
        tz = pytz.timezone(zone_string)
    except pytz.UnknownTimeZoneError:
        raise ValueError(
            f'Unknown time zone: "{zone_string}", the available time zones are: {pytz.all_timezones}'
        )
    td = tz.utcoffset(dt)
    assert td is not None, (
        f'Zone "{zone_string}" requires a datetime object to calculate the offset.'
    )
    offset += td.total_seconds() / 3600
    return offset


def wait_for_condition(
    is_successful: Callable[[], bool],
    timeout_message: str,
    timeout_seconds: float = 5,
    check_interval_seconds: float = 0.25,
) -> float:
    """Wait for the given condition to be true, or raise a TimeoutError
    if the condition is not met within the given timeout. The condition
    is passed as a function that will be called periodically.

    Args:
        is_successful:             A function that returns True if the condition is met.
        timeout_message:           The message to include in the TimeoutError.
        timeout_seconds:           The maximum time to wait for the condition to be met.
        check_interval_seconds:    How long to wait inbetween `is_successful()` calls.

    Returns:        The time it took for the condition to be met in seconds."""

    start_time = time.time()
    while True:
        now = time.time()
        if is_successful():
            return now - start_time
        if (now - start_time) > timeout_seconds:
            raise TimeoutError(timeout_message)
        time.sleep(check_interval_seconds)


_ISO_8601_PATTERN_1 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$")
_ISO_8601_PATTERN_2 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
_ISO_8601_PATTERN_3 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+|-)\d{2}:\d{2}$")
_ISO_8601_PATTERN_4 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+|-)\d{4}$")
_ISO_8601_PATTERN_5 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+|-)\d{2}$")


def parse_iso_8601_datetime(s: str) -> datetime.datetime:
    """Parse a datetime string from various formats and return a datetime object.

    ISO 8601 supports time zones as `<time>Z`, `<time>±hh:mm`, `<time>±hhmm` and
    `<time>±hh`. However, only the second format is supported by `datetime.datetime.fromisoformat()`
    (`HH[:MM[:SS[.fff[fff]]]][+HH:MM[:SS[.ffffff]]]`).

    This function supports parsing alll ISO 8601 time formats."""

    if _ISO_8601_PATTERN_1.match(s) is not None:
        return datetime.datetime.fromisoformat(s)
    elif _ISO_8601_PATTERN_2.match(s) is not None:
        return datetime.datetime.fromisoformat(s[:-1] + "+00:00")
    elif _ISO_8601_PATTERN_3.match(s) is not None:
        return datetime.datetime.fromisoformat(s)
    elif _ISO_8601_PATTERN_4.match(s) is not None:
        return datetime.datetime.fromisoformat(s[:-2] + ":" + s[-2:])
    elif _ISO_8601_PATTERN_5.match(s) is not None:
        return datetime.datetime.fromisoformat(s + ":00")
    else:
        raise ValueError(f"Invalid datetime string: {s}")


def datetime_span_intersection(
    dt_span_1: tuple[datetime.datetime, datetime.datetime],
    dt_span_2: tuple[datetime.datetime, datetime.datetime],
) -> tuple[datetime.datetime, datetime.datetime] | None:
    """Check if two datetime spans overlap.

    Args:
        dt_span_1: The first datetime span (start, end).
        dt_span_2: The second datetime span (start, end).

    Returns:
        The intersection of the two datetime spans or None if they do
        not overlap. Returns None if the intersection is a single point.
    """

    if dt_span_1[0] > dt_span_1[1]:
        raise ValueError("Invalid dt_span_1: start time is after end time")
    if dt_span_2[0] > dt_span_2[1]:
        raise ValueError("Invalid dt_span_2: start time is after end time")

    if dt_span_1[0] >= dt_span_2[1]:
        return None

    if dt_span_1[1] <= dt_span_2[0]:
        return None

    min_start = max(dt_span_1[0], dt_span_2[0])
    max_end = min(dt_span_1[1], dt_span_2[1])
    if min_start == max_end:
        return None
    return (min_start, max_end)


def date_span_intersection(
    d_span_1: tuple[datetime.date, datetime.date],
    d_span_2: tuple[datetime.date, datetime.date],
) -> tuple[datetime.date, datetime.date] | None:
    """Check if two date spans overlap. This functions behaves
    differently from `datetime_span_intersection` in that it
    returns a single point as an intersection if the two date
    spans overlap at a single date.

    Args:
        d_span_1: The first date span (start, end).
        d_span_2: The second date span (start, end).

    Returns:
        The intersection of the two date spans or None if they do
        not overlap.
    """

    dt_intersection = datetime_span_intersection(
        (
            datetime.datetime.combine(d_span_1[0], datetime.time.min),
            datetime.datetime.combine(d_span_1[1], datetime.time.max),
        ),
        (
            datetime.datetime.combine(d_span_2[0], datetime.time.min),
            datetime.datetime.combine(d_span_2[1], datetime.time.max),
        ),
    )
    if dt_intersection is None:
        return None
    return (dt_intersection[0].date(), dt_intersection[1].date())


class ExponentialBackoff:
    """Exponential backoff e.g. when errors occur. First try again in 1 minute,
    then 4 minutes, then 15 minutes, etc.. Usage:

    ```python
    exponential_backoff = ExponentialBackoff(
        log_info=logger.info, buckets= [60, 240, 900, 3600, 14400]
    )

    while True:
        try:
            # do something that might fail
            exponential_backoff.reset()
        except Exception as e:
            logger.exception(e)
            exponential_backoff.sleep()
    ```"""

    def __init__(
        self,
        log_info: Callable[[str], None] | None = None,
        buckets: list[int] = [60, 240, 900, 3600, 14400],
    ) -> None:
        """Create a new exponential backoff object.

        Args:
            log_info: The function to call when logging information.
            buckets:  The buckets to use for the exponential backoff.
        """

        self.buckets = buckets
        self.bucket_index = 0  # index of the next wait time bucket
        self.log_info = log_info

    def sleep(self, max_sleep_time: float | None = None) -> float:
        """Wait and increase the wait time to the next bucket.

        Args:
            max_sleep_time: The maximum time to sleep. If None, no maximum is set.

        Returns:
            The amount of seconds waited.
        """

        sleep_seconds = float(self.buckets[self.bucket_index])
        if max_sleep_time is not None:
            sleep_seconds = min(sleep_seconds, max_sleep_time)

        minutes = math.floor(sleep_seconds / 60)
        seconds = sleep_seconds % 60

        message = "waiting for"
        if minutes > 0:
            message += f" {minutes} minute(s)"
            if seconds > 0:
                message += " and"
        if seconds > 0:
            message += f" {round(seconds, 2)} second(s)"
        if self.log_info is not None:
            self.log_info(message)

        time.sleep(seconds)
        for i in range(1, minutes, 1):
            time.sleep(60)
            if self.log_info is not None:
                self.log_info(f"{minutes - i} minute(s) remaining")
        time.sleep(60)

        self.bucket_index = min(self.bucket_index + 1, len(self.buckets) - 1)
        return sleep_seconds

    def reset(self) -> None:
        """Reset the waiting period to the first bucket"""

        self.bucket_index = 0


@contextlib.contextmanager
def timed_section(label: str) -> Generator[None, None, None]:
    """Time a section of code and print the duration.
    Usage example:

    ```python
    with timed_section("my_section"):
        do_something()
    ```
    """

    start = time.time()
    yield
    end = time.time()
    print(f"{label}: {end - start:6.3f}s")


_JDN_BASE_DTS = {
    "JDN": datetime.datetime(2000, 1, 1, 12, 0, 0),
    "MJD": datetime.datetime(1858, 11, 17, 0, 0, 0),
    "MJD2K": datetime.datetime(2000, 1, 1, 0, 0, 0),
}
_JDN_BASE_NUMS = {
    "JDN": 2451545.0,
    "MJD": 0.0,
    "MJD2K": 0.0,
}


def datetime_to_julian_day_number(
    dt: datetime.datetime,
    variant: Literal["JDN", "MJD", "MJD2K"],
) -> float:
    """Convert a datetime to a Julian Day Number (JDN) or MJD/MJD2K.

    The Julian Day Number (JDN) is the continuous count of days since the beginning
    of the Julian Period on January 1, 4713 BC. THe modified variant MJD starts
    counting from November 17, 1858 at 00:00:00 UTC, and MJD2K starts counting
    from January 1, 2000 at 00:00:00 UTC.

    Args:
        dt: The datetime to convert.
        variant: The variant of the Julian Day Number ("JDN", "MJD", "MJD2K").

    Returns:
        The Julian Day Number as a float.
    """

    assert variant in _JDN_BASE_DTS, f"Invalid variant: {variant}"
    base_dt = _JDN_BASE_DTS[variant]
    base_num = _JDN_BASE_NUMS[variant]

    delta = dt - base_dt
    return base_num + delta.days + (delta.seconds + delta.microseconds / 1_000_000) / 86400.0


def julian_day_number_to_datetime(
    jdn: float,
    variant: Literal["JDN", "MJD", "MJD2K"],
) -> datetime.datetime:
    """Convert a Julian Day Number (JDN) or MJD/MJD2K to a datetime.

    The Julian Day Number (JDN) is the continuous count of days since the beginning
    of the Julian Period on January 1, 4713 BC. THe modified variant MJD starts
    counting from November 17, 1858 at 00:00:00 UTC, and MJD2K starts counting
    from January 1, 2000 at 00:00:00 UTC.

    This function was validated against
    https://ssd.jpl.nasa.gov/tools/jdc/#/cd

    Args:
        jdn: The Julian Day Number to convert.
        variant: The variant of the Julian Day Number ("JDN", "MJD", "MJD2K").

    Returns:
        The corresponding datetime.
    """

    assert variant in _JDN_BASE_DTS, f"Invalid variant: {variant}"
    base_dt = _JDN_BASE_DTS[variant]
    base_num = _JDN_BASE_NUMS[variant]

    delta_days = jdn - base_num
    delta_whole_days = int(delta_days)
    delta_fractional_day = delta_days - delta_whole_days

    delta_seconds = int(delta_fractional_day * 86400)
    delta_microseconds = int((delta_fractional_day * 86400 - delta_seconds) * 1_000_000)

    return base_dt + datetime.timedelta(
        days=delta_whole_days,
        seconds=delta_seconds,
        microseconds=delta_microseconds,
    )
