"""
Typecasting for NYCDB

All values are converted into a suitable python class before
being passed to psycopg to be inserted into postgres.
See https://www.psycopg.org/psycopg3/docs/basic/adapt.html
for how psycopg converts python types into postgres types
"""

import copy
import re
import datetime
from decimal import Decimal, InvalidOperation
from collections.abc import Iterable


YES_VALUES = [
    1,
    True,
    "T",
    "t",
    "true",
    "True",
    "TRUE",
    "1",
    "y",
    "Y",
    "YES",
    "Yes",
    "x",
    "X",
]

NO_VALUES = [
    "0",
    0,
    False,
    "False",
    "f",
    "F",
    "false",
    "FALSE",
    "N",
    "n",
    "NO",
    "No",
    "no",
]

INTEGER_TYPES = ["integer", "smallint", "bigint", "int"]

# For 2-digit year values, decide when 19XX or 20XX
CENTURY_THRESHOLD = 40


def downcase_fields_and_values(d):
    """downcase keys and values in dictionary"""
    return dict((k.lower(), v.strip().lower()) for k, v in d.items())


def _normalize_number_string(s: str) -> str:
    """strip currency formatting and normalize comma/dot decimal separators"""
    s = s.strip().replace("$", "").replace(" ", "")
    if "," not in s:
        return s
    if "." in s:
        if s.rfind(",") > s.rfind("."):
            return s.replace(".", "").replace(",", ".")
        return s.replace(",", "")
    if s.count(",") > 1:
        return s.replace(",", "")
    before, after = s.split(",", 1)
    if len(after) == 3 and after.isdigit():
        return before + after
    return before + "." + after


def integer(i):
    """parse integers from strings, including $ and thousands commas"""
    if i is None:
        return None

    if isinstance(i, int):
        return i
    try:
        int_str = _normalize_number_string(str(i))

        if int_str == "." or int_str == "":
            return None
        elif "." in int_str:
            return int(int_str.split(".")[0])
        else:
            return int(int_str)

    except ValueError:
        return None


def text(x):
    if x is None:
        return None
    s = str(x).strip()
    if s == "":
        return None
    else:
        return s


def char(x, n):
    if x is None:
        return None
    val = str(x)
    if len(val) > n:
        return val.strip()[0:n]
    else:
        return val


def numeric(x):
    """parse decimals from strings, including $ and thousands commas"""
    if x is None:
        return None
    if isinstance(x, Decimal):
        return x
    if isinstance(x, (int, float)):
        try:
            return Decimal(x)
        except (InvalidOperation, TypeError):
            return None
    try:
        normalized = _normalize_number_string(str(x))
        if normalized == "." or normalized == "":
            return None
        return Decimal(normalized)
    except (InvalidOperation, TypeError):
        return None


def to_float(x):
    if x is None:
        return None

    if isinstance(x, float):
        return x

    try:
        return float(x)
    except ValueError:
        return None


def mm_dd_yyyy(date_str):
    try:
        month, day, year = map(int, date_str[0:10].split("/"))
        if len(str(year)) == 2:
            year = f"20{year}" if year < CENTURY_THRESHOLD else f"19{year}"
        return datetime.date(int(year), month, day)
    except ValueError:
        return None


# TODO: allow for different date inputs besides mm/dd/yyyy
#  03/04/2015 12:00:00 AM
def date(x):
    if x is None:
        return None

    if isinstance(x, (datetime.date, datetime.datetime)):
        return x
    # checks for 2018-12-31 date input
    if re.match(r"\d{4}-\d{1,2}-\d{1,2}", x):
        try:
            return datetime.datetime.strptime(x, "%Y-%m-%d").date()
        except ValueError:
            return None
    # checks for 20181231 date input
    elif re.match(r"[0-9]{8}", x):
        try:
            return datetime.datetime.strptime(x, "%Y%m%d").date()
        except ValueError:
            return None
    # checks for 09/30/2018 and 9/2/2022 and 9/30/22 date inputs
    elif re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", x):
        return mm_dd_yyyy(x)
    # checks for 12/31/2018 12:00:00 AM date input
    elif len(x) == 22 and len(x[0:10].split("/")) == 3:
        return mm_dd_yyyy(x)
    else:
        return None


def time(x):
    """
    Converts string into datetime.time
    Example inputs: '13:01:00', '13:1:0', '01:01:00 PM'
    """
    if isinstance(x, datetime.time):
        return x
    if isinstance(x, str):
        try:
            time_str = re.compile(r"\s+").sub(' ', x.strip().upper())
            if re.match(r"^\d{1,2}:\d{1,2}:\d{1,2}\s[AP]M$", time_str):
                return datetime.datetime.strptime(time_str, '%I:%M:%S %p').time()
            elif re.match(r"^\d{1,2}:\d{1,2}:\d{1,2}$", time_str):
                return datetime.datetime.strptime(time_str, '%H:%M:%S').time()
        except ValueError:
            return None


def timestamp(x):
    """
    Converts string into datetime.datetime
    Example inputs: '2020-12-31 13:01:01', '2020-12-31 01:01:01 PM'
    """
    if x is None:
        return None

    if isinstance(x, datetime.datetime):
        return x
    x_parts = x.strip().split(" ", 1)
    if len(x_parts) == 2:
        try:
            return datetime.datetime.combine(date(x_parts[0]), time(x_parts[1]))
        except TypeError:
            return None
        except ValueError:
            return None


def boolean(x):
    if x in YES_VALUES:
        return True
    elif x in NO_VALUES:
        return False
    else:
        return None


def text_array(x, sep=","):
    if x is None:
        return None
    return x.strip().split(sep)


def char_cast(n):
    n = copy.copy(n)

    def to_char(x):
        return char(x, n)

    return to_char


class Typecast:
    def __init__(self, schema):
        self.table_name = schema.get('table_name')
        self.fields = downcase_fields_and_values(schema["fields"])
        self.cast = self.generate_cast()

    def check_headers(self, row: dict):
        for column in map(lambda x: x.lower(), row.keys()):
            if column not in self.cast:
                raise AttributeError(f"The column '{column}' in the data is not found in the schema. Please verify the columns names for schema {self.table_name} are correct.")

    def cast_rows(self, rows: Iterable) -> Iterable:
        """
        transforms row values into their python types
        """
        for row in rows:
            yield self.cast_row(row)

    def cast_row(self, row):
        """
        Converts values of dictionary by type of dataset
        input: Dict
        output: Dict
        """
        try:
            d = {}
            for column, val in row.items():
                d[column] = self.cast[column.lower()](val)
            return d
        except:
            # print the row for debugging:
            print(row)
            raise

    def generate_cast(self):
        """
        Generates conversation table for dataset schema
        """
        d = {}
        for k, v in self.fields.items():
            if "serial" in v:
                continue
            elif v[0:4] == "char":
                n = int(re.match(r"char\((\d+)\)", v).group(1))
                d[k] = char_cast(n)
            elif v in INTEGER_TYPES:
                d[k] = lambda x: integer(x)
            elif v == "text":
                d[k] = lambda x: text(x)
            elif v == "boolean":
                d[k] = lambda x: boolean(x)
            elif "timestamp" in v:
                d[k] = lambda x: timestamp(x)
            elif v == "date":
                d[k] = lambda x: date(x)
            elif "time" in v:
                d[k] = lambda x: time(x)
            elif v in ["real", "double precision"]:
                d[k] = lambda x: to_float(x)
            elif v == "numeric":
                d[k] = lambda x: numeric(x)
            elif v == "text[]":
                d[k] = lambda x: text_array(x)
            else:
                d[k] = lambda x: x
        return d
