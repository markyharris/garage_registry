"""X1/9 VIN / chassis-number decoder for the Research page.

Pure functions, no database access: decode_x19_vin() takes the raw
text a visitor typed and returns a structured breakdown — which of
the three known X1/9 number formats it matches, a row per field
(positions, characters, meaning), and advisory notes (check-digit
verdict, serial-based year estimate, misread-character warnings).

The check-digit tables are the standard North American ones, the
same values views.py uses for its soft VIN warning. The serial
year ranges were derived on Dec 14, 2026 from the 192 registry cars
whose recorded year and readable serial agree cleanly — they are
an estimate from the registry's own records, not factory data,
and the decoder says so wherever it uses them.
"""

# Standard VIN character values and position weights (position 9,
# the check digit itself, has weight 0).
_VALUES = {
    **{str(d): d for d in range(10)},
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9, "S": 2,
    "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

# Position 10 of a North American VIN: the model-year code.
_YEAR_LETTERS = {
    "A": 1980, "B": 1981, "C": 1982, "D": 1983, "E": 1984,
    "F": 1985, "G": 1986, "H": 1987, "J": 1988, "K": 1989,
}

_MAKERS = {"ZFA": "Fiat", "ZBB": "Bertone"}

# (year, lowest serial, highest serial) among the registry's own
# cars, Dec 14, 2026. Adjacent years overlap — production did not
# stop neatly at a round number — so an estimate can span years.
_SERIAL_YEAR_RANGES = [
    (1973, 344, 4738),
    (1974, 8197, 25692),
    (1975, 27132, 39957),
    (1976, 4823, 66954),
    (1977, 58804, 79314),
    (1978, 76451, 95880),
    (1979, 94393, 105768),
    (1980, 115279, 135405),
    (1981, 122947, 143775),
    (1982, 143093, 145971),
    (1983, 148063, 151040),
    (1984, 150142, 151922),
    (1985, 154017, 158882),
    (1986, 154193, 159500),
    (1987, 158576, 162561),
    (1988, 162526, 163841),
    (1989, 163587, 163587),
]


def _expected_check_digit(vin):
    """The character position 9 should hold, or None when the VIN
    contains a character with no check-digit value."""
    if any(c not in _VALUES for c in vin):
        return None
    total = sum(_VALUES[c] * w for c, w in zip(vin, _WEIGHTS))
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def _serial_years(serial):
    """Registry years whose serial range contains this serial."""
    return [y for y, lo, hi in _SERIAL_YEAR_RANGES if lo <= serial <= hi]


def _serial_note(serial):
    years = _serial_years(serial)
    if not years:
        return (
            f"The serial {serial} falls outside the serial ranges of "
            "the cars in this registry, so no year estimate is "
            "available from registry records."
        )
    if len(years) == 1:
        span = str(years[0])
    else:
        span = f"{years[0]}–{years[-1]}"
    return (
        f"Year estimate: serial {serial} falls within the serial "
        f"range of {span} cars in this registry. The ranges come "
        "from the registry's own records, so treat this as an "
        "estimate, not a factory code."
    )


def _maker_row(vin):
    maker = _MAKERS[vin[:3]]
    return (
        "1–3", vin[:3],
        f"Maker — {maker}, Italy. Fiat built the X1/9 first; "
        "Bertone took over production in the early 1980s, and its "
        "cars carry the ZBB code.",
    )


def _plant_row(vin):
    return (
        "11", vin[10],
        "Assembly plant code. 7 is found on most cars in this "
        "registry; 8 appears on some 1981–82 Fiat-built cars and "
        "0 on a few European-format cars.",
    )


def _serial_row(vin):
    return (
        "12–17", vin[11:],
        "Serial (production sequence) number — the same sequence "
        "runs through all three number formats.",
    )


def _decode_us(v):
    rows = [_maker_row(v)]
    rows.append((
        "4–5", v[3:5],
        "Model code — BS identifies the X1/9 in North American VINs.",
    ))
    rows.append((
        "6–7", v[5:7],
        "Constant filler — 00 on every North American X1/9 in "
        "this registry.",
    ))
    if v[7] == "A":
        rows.append((
            "8", "A",
            "Constant on every North American car in this registry, "
            "all of them 1500 models.",
        ))
    else:
        rows.append((
            "8", v[7],
            "Every North American car in this registry has A here, "
            "so this character is worth double-checking.",
        ))
    rows.append((
        "9", v[8],
        "Check digit — calculated from the other 16 characters to "
        "catch copying errors.",
    ))
    notes = []
    expected = _expected_check_digit(v)
    if expected is None:
        notes.append(
            "The check digit cannot be verified: the number "
            "contains a character that has no check-digit value."
        )
    elif v[8] == expected:
        notes.append(
            "Check digit: correct — position 9 matches the value "
            "calculated from the other characters."
        )
    elif v[8] not in "0123456789X":
        notes.append(
            f"Check digit: position 9 holds {v[8]}, which can never "
            f"be a check digit — the calculated value is {expected}, "
            "so this character has probably been misread or mistyped."
        )
    else:
        notes.append(
            f"Check digit: does not compute — position 9 shows "
            f"{v[8]} but the other characters calculate to "
            f"{expected}, so one character is likely wrong."
        )
    year = _YEAR_LETTERS.get(v[9])
    if year:
        rows.append((
            "10", v[9],
            f"Model year code — {v[9]} stands for {year}.",
        ))
    else:
        rows.append((
            "10", v[9],
            "Model year code — but this is not a valid year letter "
            "(1980–1989 run A through K, skipping I), so the "
            "character has probably been misread.",
        ))
    rows.append(_plant_row(v))
    rows.append(_serial_row(v))
    serial = int(v[11:]) if v[11:].isdigit() else None
    if serial is not None:
        notes.append(_serial_note(serial))
        years = _serial_years(serial)
        if year and years and year not in years:
            notes.append(
                f"One caution: the serial points to {years[0]}–"
                f"{years[-1]} in registry records while the year "
                f"code says {year} — one of the two may have been "
                "recorded wrong for this car."
            )
    return "North American VIN (17 characters)", rows, notes


def _decode_euro(v):
    rows = [_maker_row(v)]
    rows.append((
        "4–8", v[3:8],
        "Model code — 128 is the X1/9 family code and AS the X1/9 "
        "body code, the same prefix the pre-1981 chassis numbers use.",
    ))
    notes = []
    if v[8] == "0":
        rows.append((
            "9", "0",
            "A fixed 0 — European-format numbers have no check "
            "digit, so there is nothing to verify here. (Running "
            "one of these through a North American check-digit "
            "calculator gives a meaningless result.)",
        ))
    else:
        rows.append((
            "9", v[8],
            "Expected to be a fixed 0 on European-format numbers — "
            "this position is not a check digit.",
        ))
        if v[8] == "O":
            notes.append(
                "Position 9 shows the letter O, which never appears "
                "in a real VIN — it is almost certainly a misread 0."
            )
    rows.append((
        "10", v[9],
        "A fixed 0 — European-format numbers carry no model-year "
        "code, which is why the year of these cars is estimated "
        "from the serial instead.",
    ))
    rows.append(_plant_row(v))
    rows.append(_serial_row(v))
    if v[11:].isdigit():
        notes.append(_serial_note(int(v[11:])))
    return "European-format VIN (17 characters)", rows, notes


def _decode_pre81(v):
    rows = [(
        "1–5", "128AS",
        "Model and body code — 128 is the X1/9 family code and AS "
        "the X1/9 body code. Cars built before the 17-character "
        "VIN era carry this chassis number instead of a VIN.",
    )]
    notes = [
        "These numbers have no check digit and no year code — the "
        "year can only be estimated from the serial.",
    ]
    rest = v[5:]
    digits = rest.lstrip("0") or "0"
    if rest.isdigit():
        rows.append((
            "6 onward", rest,
            "Serial (production sequence) number.",
        ))
        notes.append(_serial_note(int(digits)))
    elif rest and rest.replace("O", "0").isdigit():
        rows.append((
            "6 onward", rest,
            "Serial (production sequence) number — reading the "
            "letter O as the digit 0, the usual misreading.",
        ))
        notes.append(
            "The serial contains the letter O, which never appears "
            "in a real chassis number — read it as the digit 0."
        )
        notes.append(_serial_note(int(digits.replace("O", "0"))))
    elif not rest:
        notes.append(
            "No serial digits follow the 128AS prefix in this "
            "number, so there is nothing further to decode."
        )
    else:
        notes.append(
            "The characters after 128AS are not a plain serial "
            "number, so no year estimate is available."
        )
    return "Pre-1981 chassis number", rows, notes


def decode_x19_vin(raw):
    """Decode an X1/9 VIN or chassis number.

    Returns a dict with the cleaned number, a family key and label,
    the breakdown rows (positions, characters, meaning) and a list
    of advisory notes."""
    v = (raw or "").strip().upper().replace(" ", "")
    result = {"cleaned": v, "family": "unknown", "rows": [], "notes": []}
    if not v:
        return result
    if v.startswith("128AS"):
        family, rows, notes = _decode_pre81(v)
        result.update(family="pre81", label=family, rows=rows, notes=notes)
        return result
    if len(v) == 17 and v.startswith(("ZFA128", "ZBB128")):
        family, rows, notes = _decode_euro(v)
        result.update(family="euro17", label=family, rows=rows, notes=notes)
        return result
    if len(v) == 17 and v.startswith(("ZFABS", "ZBBBS")):
        family, rows, notes = _decode_us(v)
        result.update(family="us17", label=family, rows=rows, notes=notes)
        return result
    # Unknown format: still say what can be recognized.
    if v[:3] in _MAKERS:
        result["rows"].append(_maker_row(v))
    notes = result["notes"]
    bad = [c for c in "IOQ" if c in v]
    if bad:
        notes.append(
            "It contains "
            + " and ".join(bad)
            + " — letters that never appear in a real VIN, so a "
            "character has probably been misread (O for 0 is the "
            "usual one)."
        )
    notes.append(
        f"It is {len(v)} characters long and does not match a "
        "known X1/9 format. Known formats: 128AS… chassis numbers "
        "(pre-1981), ZFA128AS… / ZBB128AS… (European, 17 "
        "characters) and ZFABS… / ZBBBS… (North American, 17 "
        "characters)."
    )
    result["label"] = "Not a recognized X1/9 number format"
    return result
