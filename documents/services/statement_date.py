import re
from datetime import date

DATE_TOKEN = re.compile(r"(?<![0-9A-Za-z.])(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2}))?(?![0-9A-Za-z])")


def statement_date_from_filename(filename, today):
    parsed = []
    for match in DATE_TOKEN.finditer(filename):
        day, month = int(match.group(1)), int(match.group(2))
        year_token = match.group(3)
        years = (
            [2000 + int(year_token) if len(year_token) == 2 else int(year_token)]
            if year_token
            else [today.year - 1, today.year, today.year + 1]
        )
        dates = []
        for year in years:
            try:
                dates.append(date(year, month, day))
            except ValueError:
                continue
        if not dates:
            continue
        parsed.append(
            dates[0] if year_token else min(dates, key=lambda value: abs((value - today).days))
        )
    unique = set(parsed)
    return next(iter(unique)) if len(unique) == 1 else None
