"""Low-9 signals (TD Buy Setup completions), as streaming strategies.

Each strategy is fed one Bar at a time through on_bar(state, bar) and returns True on
the bar whose CLOSE completes the signal. It holds only its own running state.
"""
from ..signals import TDSetup, WeeklyTDSetup

class DailyLow9:
    name = "daily_low9"
    description = "Daily TD buy setup completes (9th consecutive close below the close 4 bars earlier, after a price flip)."

    def new_state(self):
        return TDSetup("buy")

    def on_bar(self, st, bar):
        return st.update(bar.close) == 9

class WeeklyLow9:
    name = "weekly_low9"
    description = ("Weekly TD buy setup completes on a finished week (signal at the week's last close; "
                   "entry next trading day).")

    def new_state(self):
        return WeeklyTDSetup("buy")

    def on_bar(self, st, bar):
        before = st.weekly
        after = st.update(bar.close, bar.week_end)
        return bar.week_end and after == 9 and before != 9

class DoubleLow9:
    name = "double_low9"
    description = ("Daily and weekly both at 9 or more (weekly as of today's close, as a chart shows it "
                   "mid-week); fires on the first day both hold.")

    def new_state(self):
        return [TDSetup("buy"), WeeklyTDSetup("buy"), False]

    def on_bar(self, st, bar):
        daily, weekly, was = st
        dc = daily.update(bar.close)
        weekly.update(bar.close, bar.week_end)
        now = dc >= 9 and weekly.provisional >= 9
        st[2] = now
        return now and not was

class _Short:
    direction = "short"

class DailyHigh9(_Short):
    name = "daily_high9"
    description = "Daily TD sell setup completes (9th consecutive close above the close 4 bars earlier); measured as a short."

    def new_state(self):
        return TDSetup("sell")

    def on_bar(self, st, bar):
        return st.update(bar.close) == 9

class WeeklyHigh9(_Short):
    name = "weekly_high9"
    description = "Weekly TD sell setup completes on a finished week; measured as a short."

    def new_state(self):
        return WeeklyTDSetup("sell")

    def on_bar(self, st, bar):
        before = st.weekly
        after = st.update(bar.close, bar.week_end)
        return bar.week_end and after == 9 and before != 9

class DoubleHigh9(_Short):
    name = "double_high9"
    description = "Daily and weekly sell setups both at 9 or more; fires on the first day both hold; measured as a short."

    def new_state(self):
        return [TDSetup("sell"), WeeklyTDSetup("sell"), False]

    def on_bar(self, st, bar):
        daily, weekly, was = st
        dc = daily.update(bar.close)
        weekly.update(bar.close, bar.week_end)
        now = dc >= 9 and weekly.provisional >= 9
        st[2] = now
        return now and not was

ALL = [DailyLow9(), WeeklyLow9(), DoubleLow9()]
HIGH = [DailyHigh9(), WeeklyHigh9(), DoubleHigh9()]
