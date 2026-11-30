# Brief: Material buttons in Toga's Android backend

Make `toga.Button` on Android look like a current Material button. Today it doesn't: it's grey, its text is ALL CAPS, and its shape is the old AppCompat one.

## What I found (from Temp Tracker: Toga 0.5.7, Samsung S24 Ultra, Android 16)

- **The class:** `toga_android/widgets/button.py` creates a plain `android.widget.Button`. Under any AppCompat or MaterialComponents base theme, it gets AppCompat's `android:buttonStyle`, which is grey with all-caps text.
- **No theme fixes it:** the Material library's themes, including `Theme.Material3.*`, don't style `android.widget.Button`. They only define `materialButtonStyle`, which applies to `com.google.android.material.button.MaterialButton`. I checked `material-1.13.0`'s `values.xml`, and it has no `buttonStyle` or `android:buttonStyle` items.
- **No style property fixes it:** Toga's style API has no text-case or corner-shape properties. `background_color` works today through `set_background_filter`, a colour filter on the existing drawable.
- **Precedent:** `toga_android/widgets/optioncontainer.py` already uses the Material library's `BottomNavigationView` when the library is present, and raises a clear error when it isn't.

## Suggested work

1. Branch from the latest `beeware/main`, not the `cocoa-disable-window-tabbing` checkout.
2. Most likely, the Android backend should create a `MaterialButton` when the Material library is available. Decide whether to fall back to `android.widget.Button` without it, or follow `OptionContainer`'s approach.
3. Check that every Button feature still works:
   - text, icon and enabled;
   - `background_color`: MaterialButton probably wants `setBackgroundTintList` rather than a colour filter;
   - `color` and font;
   - sizing and `rehint`.
4. **Base theme:** sentence case and the modern shape probably also need a `Theme.Material3.*` base theme, because MaterialComponents buttons are still all caps. If that means changing Briefcase's Android template, it's a separate change.
5. **Possible new API:** a primary versus secondary button. With MaterialButton, every button is filled with the primary colour. Temp Tracker wants one filled main action per screen and quieter secondary ones.
6. **Tests:** run the testbed button tests (`testbed/tests/widgets/test_button.py` and the Android probe) on an emulator, not the phone, because Temp Tracker uses the phone. Add a changenote in `changes/`.

## How Temp Tracker would try it

Point Temp Tracker's Android requirements at the worktree's `core` and `android` folders, instead of `toga-android~=0.5.0`.
