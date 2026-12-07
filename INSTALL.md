# Build Family Calendar Converter with GitHub

You do **not** need to install Python, PyInstaller, or any development tools on
your computer.

GitHub Actions builds the Windows application for you.

## 1. Create a GitHub repository

1. Go to https://github.com and sign in.
2. Click the **+** icon in the upper-right corner.
3. Choose **New repository**.
4. Enter a repository name, for example: `FamilyCalendarConverter`.
5. Choose **Private** or **Public**.
6. Click **Create repository**.

## 2. Upload the project

1. On the new repository page, click **uploading an existing file**.
2. Drag in **all files and folders** from this project.
3. Make sure the hidden `.github` folder is included.
4. GitHub needs this file:

   `.github/workflows/build-windows.yml`

5. Add a short commit message, such as `Add Family Calendar Converter`.
6. Click **Commit changes**.

If GitHub does not allow you to upload a folder directly, create the folders in
GitHub using **Add file → Create new file** and enter paths such as:

```text
app/main.py
```

GitHub will create the `app` folder automatically.

## 3. Start the Windows build

1. Open the **Actions** tab in your GitHub repository.
2. Select **Build Windows Application**.
3. Click **Run workflow**.
4. Click the green **Run workflow** button.
5. Wait for the workflow to finish.

## 4. Download the application

1. When the workflow shows a green check mark, open that workflow run.
2. Scroll to the **Artifacts** section.
3. Download **FamilyCalendarConverter-Windows**.
4. Unzip the downloaded file.
5. Open the `FamilyCalendarConverter` folder.
6. Double-click `FamilyCalendarConverter.exe`.

## 5. Move the application

You can copy the entire `FamilyCalendarConverter` folder to another folder,
a USB drive, or another Windows 10/11 64-bit computer.

The application includes Python and its libraries. It does not require Python
to be installed on the computer where it runs.

## Build status

The GitHub Actions workflow must complete successfully before you can rely on
the application. If it fails, open the workflow log in GitHub and check the
error message.
