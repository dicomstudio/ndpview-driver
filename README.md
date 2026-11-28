# ndpview-driver

`ndpview-driver` starts Hamamatsu NDP.view2, optionally opening an NDPI slide.

## Install

From the project directory, install the project with Poetry:

```sh
poetry install
```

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
on the development computer).

Use `--exit` to request that the viewer close after five seconds. Override the
delay with `--exit-delay`:

```sh
poetry run ndpview-driver --exit
poetry run ndpview-driver --exit --exit-delay 10
```

If NDP.view2 is installed elsewhere, provide its path with `--ndpview`.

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
