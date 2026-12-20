import datetime

import openpyxl
import pytest

from nycdb.annual_sales import AnnualSales
from nycdb.transform import with_bbl

# 469 State Street, from the 2018 Brooklyn file, minus the borough (see #268)
SALE = [
    'DOWNTOWN-FULTON MALL', '07 RENTALS - WALKUP APARTMENTS', '2B', 173, 33,
    None, 'C1', '469 STATE STREET', None, 11217, 8, 0, 8, 2000, 3200, 1910,
    2, 'C1', 3100000, datetime.datetime(2018, 11, 5)
]


# The 2019 and 2020 files store the borough as text, the 2018 files as a number
@pytest.mark.parametrize('borough', ['3', 3], ids=['text', 'number'])
def test_annual_sales_xlsx_borough(tmpdir, borough):
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.append(['BROOKLYN ANNUALIZE SALE FOR 2018.'])
    worksheet.append(['BOROUGH', 'NEIGHBORHOOD', 'BUILDING CLASS CATEGORY'])
    worksheet.append([borough] + SALE)
    path = tmpdir.join('dof_annual_sales_2018_brooklyn.xlsx').strpath
    workbook.save(path)

    rows = list(with_bbl(AnnualSales(path)))

    assert len(rows) == 1
    assert rows[0]['borough'] == '3'
    assert rows[0]['bbl'] == '3001730033'
    assert rows[0]['address'] == '469 STATE STREET'
    assert rows[0]['year'] == '2018'
