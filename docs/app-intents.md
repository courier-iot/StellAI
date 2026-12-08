# Letting Stella use your apps (StellAI 0.42)

Stella's phone action `use_my_app` drives the Stellar apps on the same phone. An app takes part by accepting one
Android intent. Until it does, Stella just opens it, and for Twin Star S she shares the note's text to it so it can be
saved.

## The intent

```
action:  <the app's package>.action.ASSIST      e.g. com.stellar.twinstar.action.ASSIST
package: <the app's package>
extras:  command  (String)  one of the commands below
         text     (String)  the words that go with it (may be empty)
         title    (String)  optional (a note's title)
         from     (String)  "com.stellai.app"
flags:   FLAG_ACTIVITY_NEW_TASK
```

Add an activity (or an invisible trampoline activity that finishes at once) with:

```xml
<activity android:name=".AssistActivity" android:exported="true" android:theme="@android:style/Theme.Translucent.NoTitleBar">
    <intent-filter>
        <action android:name="com.stellar.twinstar.action.ASSIST" />
        <category android:name="android.intent.category.DEFAULT" />
    </intent-filter>
</activity>
```

Check the `command` against the list, and treat `text` as user input: don't run it or open links from it without
asking. If the app has an app lock, show the lock first, as usual.

## Commands Stella sends

| App | Packages tried (first installed wins; otherwise found by name) | Commands |
|---|---|---|
| Twin Star S | com.stellar.twinstar | `new_note` (text, title), `search` (text), `open` |
| Stellar AutoHub | com.stellar.autohub, com.stellapp.autohub | `builds` (text: owner/repo, optional), `last_error`, `open` |
| Stellar Simulcast | com.stellar.simulcast, com.stellapp.simulcast | `airing_today`, `search` (text), `watchlist`, `open` |
| Stellar Gallery | com.stellar.gallery, com.stellapp.gallery | `search` (text), `slideshow`, `open` |
| Stellar Terminal | com.stellar.terminal, com.stellapp.terminal | `ssh` (text: a saved host's name), `open` |
| File Space S | com.stellar.filespace, com.stellapp.filespace | `search` (text), `open` |
| Starfarers S | com.stellar.starfarers, com.stellapp.starfarers | `open` |
| Stellar Disc | com.stellapp.disc | `open` (playing goes through `play_music`, downloads through `uplink_download`, which use `com.stellapp.disc.action.UPLINK`) |

Only Twin Star S's package (com.stellar.twinstar) and Stellar Disc's (com.stellapp.disc) are known for sure. If an app's
real package is different, Stella finds it by its name on the home screen, or add it to `OwnApps.APPS` in
`app/src/main/java/com/stellai/app/PeopleAndApps.kt`.

To add a command, put it in `OwnApps.APPS` (Stella's list) and in the app's handler.
