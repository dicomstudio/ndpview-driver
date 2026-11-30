# ndpview-driver

`ndpview-driver` starts Hamamatsu NDP.view2, optionally opening an NDPI slide.

## Install

From the project directory, install the project with Poetry:

```sh
poetry install
```

On Windows, the required `winsdk` dependency provides access to Windows OCR.
The driver uses OCR to read the Image Info panel for `--info` and locate the OK
button in the custom-rendered export dialog for `--export`. The `--dmp` mode
does not use OCR or `winsdk`.

## Run

Start the GUI without opening a slide:

```sh
poetry run ndpview-driver
```

Or pass the path to an existing `.ndpi` file:

```sh
poetry run ndpview-driver /path/to/slide.ndpi
```

When a file is provided, the command checks that it exists and has an `.ndpi`
extension, then passes it to NDP.view2. The default executable path is
`c:/Program Files/Hamamatsu/NDP.view/NDPView2.exe` (the installation found
on the development computer). NDP.view2 is launched with `LANG=C` and
`LC_NUMERIC=C` in its process environment to request decimal-point numeric
formatting; the driver's own environment is not changed.

Use `--exit` to close the viewer after five seconds. Override the delay with
`--exit-delay`:

```sh
poetry run ndpview-driver --exit
poetry run ndpview-driver --exit --exit-delay 10
```

Apply the English language setting and then close the viewer:

```sh
poetry run ndpview-driver --settings language=english
```

`--settings` starts NDP.view2 without a slide, opens Settings with `P`, selects
Language > English, and closes the viewer. This requires Windows; NDP.view2's
custom-rendered Settings panel is driven with window-relative mouse clicks.

Print the selected slide's Image Info table as a JSON object:

```powershell
poetry run ndpview-driver --info .\small2.ndpi
```

`--info` opens Image Info with `F`, reads its English key/value table using the
local Windows OCR engine, then presses `F` again to close the panel before
printing the JSON and closing the viewer. The JSON keys and values are strings.
Use `--exit-delay SECONDS` to wait before closing; the default delay for
`--info` is zero.

For slides with incomplete metadata, add `--allow-partial-info`. The JSON
omits fields OCR did not recognize and a warning lists them on stderr; those
fields may be absent or OCR may have failed. Filename, Image size, and
Compression must still be recognized. Without the flag, all fields are
required as before. The flag also works with `--info --controls`.

Read the Image Controls panel as a JSON object:

```powershell
poetry run ndpview-driver --controls .\small2.ndpi
```

`--controls` opens Image Controls with `I`, clicks `Reset` (which restores the
gamma to `1.0`), reports that default and Colour profile as `true`, `false`, or
`null` when the toggle is disabled, presses `I` again to close the panel, then
closes the viewer. It detects the panel and toggle state from screenshot pixels,
without requiring Windows OCR. Use `--exit-delay SECONDS` to wait before
closing; the default delay is zero.

Request both dumps in one launch:

```powershell
poetry run ndpview-driver --info --controls .\small2.ndpi
```

The command presses `F` to open Image Info, reads it, then presses `F` again
to close it. It then opens Image Controls with `I`, reads it, and presses `I`
again to close that panel. It prints one JSON object with nested `info` and
`controls` objects, then closes the viewer. Use `--exit-delay SECONDS` to
change the default zero-second exit delay.

Write a user-mode minidump of the viewer after opening a slide:

```powershell
poetry run ndpview-driver --colour_profile true --dmp small2.DMP .\small2.ndpi --exit
```

`--dmp` writes a Windows `MiniDumpWithFullMemory` dump of the NDP.view2 process
that owns the viewer window. The output path must end in `.dmp`, its directory
must already exist, and an existing file is never overwritten. The viewer
stays open unless `--exit` is provided. Full-memory dumps can be large and may
contain sensitive process data; treat them accordingly. `--colour_profile true|false` may be used with `--dmp` to
set the Colour Profile control before the dump is written.

Export an opened slide as a JPEG:

```powershell
poetry run ndpview-driver --export export.jpg .\small.ndpi
```

Choose TIFF or BMP instead with `--format`:

```powershell
poetry run ndpview-driver --format tiff --export export.tiff .\small2.ndpi --exit
poetry run ndpview-driver --format bmp --export export.bmp .\small.ndpi --exit
```

`--format` requires `--export` and accepts `jpeg` (the default), `tiff`, or
`bmp`, case-insensitively. The output extension must match the format: `.jpg`
or `.jpeg`, `.tif` or `.tiff`, or `.bmp`, respectively.

`--export` opens the slide, invokes `Ctrl+E`, confirms the export options, and
selects the format in the Windows Save dialog before saving to the specified
path. It uses local Windows OCR to locate the OK button in the English
custom-rendered Export Image dialog, whose size varies between slides. If the
button cannot be identified, the driver reports an error instead of clicking
an assumed position. If the wider OCR crop finds no match, a tighter central
crop is tried; both still require the dialog title and paired button labels.
Relative output paths use the current working
directory. The target directory must already exist, and an existing target is
not overwritten. The viewer stays open after export unless `--exit` is given.
The Windows Save dialog is located by its filename, Save, and Cancel control
IDs rather than button captions, so localized labels (for example, in French
Windows) do not affect the automation. The driver navigates to the output
directory through the dialog's address bar, enters only the filename, then
presses Enter while the filename field is focused. UI Automation may report
the native Save dialog's controls under the viewer's window; after saving, the
driver waits for those controls to disappear rather than for the viewer window
itself to close.
With `--exit`, it waits for the output file to become non-empty and stable
before closing; the default extra delay is zero for exports (five seconds for
other commands). Set `--exit-delay` to add a delay after the export completes.
It reports a timeout if the export does not finish within 30 minutes or the
viewer does not close within 30 seconds. Without `--exit`, the viewer remains
open while the export runs.

Set the Colour Profile state before exporting:

```powershell
poetry run ndpview-driver --colour_profile false --export export.jpg .\small.ndpi --exit
```

`--colour_profile` accepts `true` or `false` and requires `--export` or
`--dmp`. Before exporting or dumping, the driver opens Image Controls with `I`,
reads the current state, and toggles it if needed. A greyed-out control is
accepted for `false`, but is an error for `true`. The driver closes Image
Controls before continuing and does not click `Reset`, so the gamma value is
left unchanged.
Viewer exit behavior follows `--exit` and `--exit-delay`.

## Publishing

The GitHub Actions workflow publishes tagged package versions to TestPyPI,
then PyPI. Configure Trusted Publishers for both indexes with repository
`dicomstudio/ndpview-driver`, workflow `publish.yml`, and environments
`testpypi` and `pypi`, respectively. No API tokens are required.

Update the version in `pyproject.toml`, then push a matching `v<version>` tag
(for example, `v0.1.0`). The workflow builds the distributions once and
publishes those same files to both indexes.

If NDP.view2 is installed elsewhere, provide its path with `--ndpview`.

## GUI automation findings

NDP.view2's Settings panel is custom-rendered: UI Automation exposes the
viewer window but not the panel's Language tab or language choices. After
pressing `P`, the driver therefore uses mouse clicks relative to the maximized
viewer window instead of searching for named controls.

The Language tab is near 15% of the window width and 52% of its height. The
English choice is near 40% of the width and 31% of the height. This position
hits the UK-flag tile in the French layout and the `English` label in the
narrower English layout; the separate US-flag tile is labelled `English (US)`.
These positions were measured from the NDP.view2 Settings screen and may need
recalibration if its layout changes.

NDP.view2 reports that a restart is required after changing the language.
`--settings` closes the viewer after selecting English, so the change takes
effect the next time it is launched.

## Keyboard shortcuts

Shortcuts from the [NDP.view2 Instruction Manual](https://hamamatsu.com/content/dam/hamamatsu-photonics/sites/static/sys/en/manual/NDPview2_manual_en.pdf), version 2.10 Rev. 1:

### Windows

| Shortcut | Action |
| --- | --- |
| `F1` | Help |
| `O` | Open Browse |
| `Ctrl+W` or `Esc` | Close the current slide/tab |
| `Alt+F4` | Exit NDP.view2 |
| `T` | Show/hide tool widget |
| Arrow keys | Move the slide |
| `+`, `-`, `1`-`8` | Change magnification* |
| `Ctrl` + mouse wheel, `Page Up` / `Page Down` | Change focus plane |
| `R` | Rotate 90 degrees |
| `Ctrl` + Left/Right | Rotate by an arbitrary angle |
| `Alt+M` | Mirror image |
| `Alt+F` | Flip image |
| `Space` or `0` | Reset image |
| `Shift+S` | Synchronize/desynchronize split images |
| `Ctrl+N` | Open a new window |
| `Esc` | Close a window or finish placing a saved annotation |
| `A` | Show/hide annotations |
| `L` | Show/hide annotation list |
| `Ctrl+V` | Paste annotation |
| `Alt+E` | Export annotations |
| `W` | Toggle bird's-eye view |
| `M` | Show/hide map |
| `B` | Show/hide scale bar |
| `Ctrl+B` | Change scale-bar type |
| `G` | Show glass-slide image |
| `E` | Export view |
| `Ctrl+E` | Export image |
| `C` | Copy view |
| `Ctrl+C` | Copy image |
| `Print Screen` | Take screenshot |
| `P` | Settings |
| `I` | Image Controls |
| `F` | Image Information |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / previous tab |
| `Tab` / `Shift+Tab` | Next / previous slide in the folder |

* The `1`-`8` magnification shortcuts depend on scan mode.

### macOS differences

Use these in place of the corresponding Windows shortcuts:

| Shortcut | Action |
| --- | --- |
| `Command+Q` | Exit NDP.view2 |
| `Option` + Left/Right | Rotate by an arbitrary angle |
| `Option+M` | Mirror image |
| `Option+F` | Flip image |
| `Command+N` | Open a new window |
| `Command+V` | Paste annotation |
| `Option+E` | Export annotations |
| `Command+B` | Change scale-bar type |
| `Command+E` | Export image |
| `Command+C` | Copy image |
| `Command+Shift+3` | Take screenshot |

### Web Viewer

| Shortcut | Action |
| --- | --- |
| `R` | Rotate the image 90 degrees |
| `Alt+R` or `Ctrl+R` | Open the rotation-angle control |

## Reference

[NDP.view2 Instruction Manual](https://hamamatsu.com/content/dam/hamamatsu-photonics/sites/static/sys/en/manual/NDPview2_manual_en.pdf)
