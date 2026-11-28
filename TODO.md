# TODO

## NDP.view2 numeric locale investigation

### Findings so far

- Inspected `C:\Program Files\Hamamatsu\NDP.view\NDPView2.exe` (PE32+, x64).
- The executable imports `GetUserDefaultLCID`, `GetLocaleInfoW`, and
  `GetLocaleInfoEx` from `KERNEL32.dll`, with direct call sites for these APIs.
- Identified constant `GetLocaleInfo*` requests for language, country, code
  page, and short-date information. No identified constant request asks for
  `LOCALE_SDECIMAL` (`0x0E`).
- One `GetLocaleInfoW` call is a generic helper whose locale-info type is
  supplied dynamically; its callers were not fully traced.
- The binary contains locale-category strings including `LC_NUMERIC` and
  `LC_ALL`, indicating locale-aware runtime support.
- No `GetNumberFormat*` or `GetCurrencyFormat*` imports or embedded API names
  were found.
- These static clues make Windows regional settings a plausible influence on
  number formatting, but do not prove that the gamma display uses the French
  decimal separator. `LANG` and `LC_NUMERIC` do not automatically change the
  locale returned by Windows locale APIs.

### Follow-up

- Trace `GetLocaleInfoW`/`GetLocaleInfoEx` at runtime while the gamma value is
  displayed. Record the locale-info type requested, especially whether
  `LOCALE_SDECIMAL` is used.
- Compare gamma formatting with the Windows regional format set to French and
  English while keeping NDP.view2's UI language unchanged.
- If those API traces do not explain the formatting, inspect the runtime's
  numeric-formatting path; static import inspection alone is inconclusive.
