#!/bin/sh
# Runs the test groups side by side: sh tests/check.sh
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d)
names=$(py -c "
import unittest
from tests import test_pilot
print(*unittest.TestLoader().getTestCaseNames(test_pilot.RunTest))")
i=0
for name in $names; do
  i=$((i + 1))
  eval "g$((i % 4))=\"\$g$((i % 4)) tests.test_pilot.RunTest.$name\""
done
(timeout 60 py -m unittest $g0 >"$out/0" 2>&1; echo "exit $?" >>"$out/0") &
(timeout 60 py -m unittest $g1 >"$out/1" 2>&1; echo "exit $?" >>"$out/1") &
(timeout 60 py -m unittest $g2 >"$out/2" 2>&1; echo "exit $?" >>"$out/2") &
(timeout 60 py -m unittest $g3 >"$out/3" 2>&1; echo "exit $?" >>"$out/3") &
(timeout 60 py -m unittest tests.test_addon tests.test_pilot.ProtocolTest tests.test_pilot.NavigatorTest \
  tests.test_pilot.RecorderTest tests.test_pilot.RouteTest >"$out/4" 2>&1; echo "exit $?" >>"$out/4") &
(timeout 60 py -m unittest tests.test_session >"$out/5" 2>&1; echo "exit $?" >>"$out/5") &
(timeout 60 py -m unittest tests.test_status >"$out/6" 2>&1; echo "exit $?" >>"$out/6") &
wait
grep -hvE '^\s*$|^-+$|^=+$|^[.s]+$' "$out"/? | cut -c1-240
