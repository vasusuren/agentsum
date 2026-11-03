import math

import pytest

from agent_manifest import jcs


def test_rfc8785_example():
    text = '{"numbers":[333333333.33333329,1E30,4.50,2e-3,0.000000000000000000000000001],"string":"\\u20ac$\\u000F\\u000aA\'\\u0042\\u0022\\u005c\\\\\\"\\/","literals":[null,true,false]}'
    assert jcs.canonicalize(jcs.loads_strict(text)) == (
        '{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"€$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.0, "0"), (-0.0, "0"), (5e-324, "5e-324"), (-5e-324, "-5e-324"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
        (9007199254740992.0, "9007199254740992"), (295147905179352830000.0, "295147905179352830000"),
        (9.999999999999997e22, "9.999999999999997e+22"), (1e23, "1e+23"), (1.0000000000000001e23, "1.0000000000000001e+23"),
        (999999999999999700000.0, "999999999999999700000"), (1e21, "1e+21"),
        (9.999999999999997e-7, "9.999999999999997e-7"), (1e-6, "0.000001"), (1e-7, "1e-7"),
        (333333333.3333332, "333333333.3333332"), (0.1, "0.1"), (100.0, "100"), (1.5, "1.5"), (123e-20, "1.23e-18"),
        (10**22, "1e+22"), (12, "12"), (-7, "-7"),
    ],
)
def test_number_serialization(value, expected):
    assert jcs.canonicalize(value) == expected


def test_key_order_utf16():
    obj = {"€": 1, "\r": 2, "😀": 3, "1": 4, "\u0080": 5, "ö": 6, "דּ": 7}
    # U+1F600 is a surrogate pair (D83D DE00) so it sorts before U+FB33 in UTF-16 order
    assert list(jcs.loads_strict(jcs.canonicalize(obj))) == ["\r", "1", "\u0080", "ö", "€", "😀", "דּ"]


def test_control_escapes():
    assert jcs.canonicalize("\b\t\n\f\r\x01\x1f\"\\/") == '"\\b\\t\\n\\f\\r\\u0001\\u001f\\"\\\\/"'


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "\ud800", {1: "x"}, object()])
def test_rejects_non_ijson(bad):
    with pytest.raises(jcs.CanonicalizationError):
        jcs.canonicalize(bad)


def test_loads_strict_rejects_duplicates_and_nan():
    with pytest.raises(jcs.CanonicalizationError):
        jcs.loads_strict('{"a":1,"a":2}')
    with pytest.raises(jcs.CanonicalizationError):
        jcs.loads_strict('[NaN]')


def test_whitespace_and_order_insensitive():
    a = jcs.loads_strict('{ "b" : [1, 2.0, {"y":true,"x":null}], "a":"\\u00e9" }')
    b = jcs.loads_strict('{"a":"é","b":[1,2,{"x":null,"y":true}]}')
    assert jcs.dumps(a) == jcs.dumps(b)
