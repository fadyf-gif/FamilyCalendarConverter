# Releasing a new version

1. Update the version number in three places (they must match):
   - `VERSION`, for example `1.3.0`
   - `version.txt` (`filevers`, `prodvers`, `FileVersion`, `ProductVersion`)
   - `android/app/build.gradle` (`versionName "1.3.0"`, and add 1 to `versionCode`)
2. Add a `## 1.3.0` section at the top of `CHANGELOG.md`.
3. Commit, then create and push the tag:

   ```
   git tag v1.3.0
   git push origin v1.3.0
   ```

   Or on GitHub: **Releases → Draft a new release → Choose a tag → type `v1.3.0`
   → Create new tag → Publish release**.

The **Release** workflow checks the tag matches `VERSION`, builds Windows and
Android, runs every test and the accuracy scorecard, and attaches the Windows
zip, the MSIX package and the APK to the release.

## Signing the Android app (one-time setup)

Without a signing key the build makes a debug APK, which installs fine for
personal use but cannot be updated from another computer's build, and cannot
go on Google Play. To make signed release builds:

1. On any computer with Java installed, create a key (keep the file and both
   passwords somewhere safe: if they are lost, the app can no longer be updated):

   ```
   keytool -genkeypair -v -keystore release.jks -keyalg RSA -keysize 2048 -validity 10000 -alias familycalendar
   ```

2. Turn it into text:
   - Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("release.jks")) | Set-Clipboard`
   - Mac/Linux: `base64 -w0 release.jks`

3. On GitHub: **Settings → Secrets and variables → Actions → New repository
   secret**, and add four secrets:
   - `ANDROID_KEYSTORE_BASE64`: the text from step 2
   - `ANDROID_KEYSTORE_PASSWORD`: the keystore password
   - `ANDROID_KEY_ALIAS`: `familycalendar`
   - `ANDROID_KEY_PASSWORD`: the key password

From then on every Android build is a signed release build. Note that a phone
with the old debug build installed has to uninstall it once before installing
the signed one.
