"""From Mentis (thevidocq/mentis, backend/app/services/answer_check/units.py, commit 50f51d2): the abbreviations
after which a full stop does not end a sentence, used by check_values. Keep it identical to Mentis's."""

import re

ABBREVIATION = re.compile(r"(?i)(?:^|[\s(])(?:dott|dott\.ssa|dr|prof|ing|sig|sigg|sig\.ra|avv|geom|rag|mr|mrs|ms|st|nr|no|"
                          r"n|vs|ca|approx|ext|int|tel|fig|art|cap|e\.g|i\.e|cf|rif)\.$")
