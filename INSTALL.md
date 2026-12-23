# Installing the open invoices report on a new PC

## Before you start

Setup takes about 20 minutes and ends with a desktop icon. Click it, and the program reads the Hashavshevet ledger cards you saved, makes an Excel report of the invoices that are really still open, and emails it.

You need:

- A Windows 10 or 11 PC with internet access.
- Permission to install programs on it.
- The email address that will send the report. With Gmail you also need 2-Step Verification turned on, because Step 4 creates an app password.
- The email addresses that should receive the report.
- The folder where you will save the ledger card exports, for example `C:\Ledgers`. The setup creates it if it doesn’t exist.

## Step 1: Install Python

The program runs on Python, a free tool, version 3.10 or newer. Skip this step if it’s already installed: open **Command Prompt**, type `py --version` and press Enter. A version of 3.10 or higher means it’s there.

1. Go to [python.org/downloads](https://www.python.org/downloads/) and click the yellow **Download Python** button.
2. Open the downloaded file.
3. On the first screen, tick **Add python.exe to PATH** at the bottom. This matters: without it the setup in Step 3 can’t find Python.
4. Click **Install Now** and wait until it says *Setup was successful*. Then click **Close**.

## Step 2: Download the program

The program is on GitHub. You don’t need a GitHub account.

1. Open [github.com/yossi-nagar/find-opened-invoices](https://github.com/yossi-nagar/find-opened-invoices).
2. Click the green **Code** button, then **Download ZIP**.
3. In your Downloads folder, right-click the ZIP file, choose **Extract All…**, type `C:\` as the destination, and click **Extract**.

You now have the folder `C:\find-opened-invoices-main`. Keep it there: the desktop icon runs the program from this folder, so don’t move or delete it. Your ledger exports and reports go in a different folder, set in Step 4.

## Step 3: Run the setup

One file does the whole installation: it prepares Python for the program, installs it, and puts the icon on the desktop.

1. Open `C:\find-opened-invoices-main` and double-click **install.bat**.
2. If a blue *Windows protected your PC* window appears, click **More info**, then **Run anyway**. Windows shows this for any file downloaded from the internet.
3. Wait about a minute while a black window shows the progress. It ends with *Setup finished*.
4. Notepad opens with the settings file. Leave it open for Step 4.

You now have an **Open invoices report** icon on the desktop: a white page with a blue question mark. If the window says *Python 3.10 or newer was not found*, go back to Step 1 and make sure **Add python.exe to PATH** is ticked.

## Step 4: Fill in the settings

The settings file says which folder to read and who gets the email. It’s the file Notepad opened in Step 3. To open it later, paste `%APPDATA%\find-opened-invoices` into the File Explorer address bar and double-click **settings.ini**.

Change the lines below, leave the rest as they are, and save with **Ctrl+S**:

| Line | What to write | Example |
| --- | --- | --- |
| `path` under `[folder]` | The folder for the ledger exports | `C:\Ledgers` |
| `default_terms` under `[report]` | The usual payment terms. Leave as is if unsure | `שוטף+30` |
| `to` under `[email]` | Who receives the report, one or more addresses separated by commas | `dana@company.co.il, avi@company.co.il` <!-- guard: allow (example addresses) --> |
| `from` under `[email]` | The address that sends the report | `office@gmail.com` <!-- guard: allow (example addresses) --> |
| `user` under `[smtp]` | The same sending address | `office@gmail.com` <!-- guard: allow (example addresses) --> |
| `password` under `[smtp]` | The app password from the steps below, without spaces | `abcdefghijklmnop` |

### Creating a Gmail app password

Gmail doesn’t accept your normal password from programs. It needs a separate 16-letter app password.

1. Sign in to the sending Gmail account and open [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). If Google says the page isn’t available, turn on 2-Step Verification first under **Security**.
2. Type a name such as `Invoices report` and click **Create**.
3. Copy the 16 letters Google shows, without the spaces, into the `password` line.

For an email provider other than Gmail, ask the provider for its SMTP server and port, and put them in the `host` and `port` lines under `[smtp]`. The settings file stays on this PC only. Anyone who can open it can see the password, so don’t send it to anyone.

## Step 5: Everyday use

Save the ledger cards to the folder, click the icon, and two Excel files arrive by email a few seconds later: the open invoices report and the ledger card.

1. In Hashavshevet, print the customer ledger card (כרטסת הנהלת חשבונות) to an **RTF file**. Include all movements since the account was last at zero, or include the opening balance (יתרת פתיחה). One file can hold many customers, and you can save several files.
2. Save the files in your folder, for example `C:\Ledgers`.
3. Double-click **Open invoices report** on the desktop.
4. A window lists the files, the number of open invoices and where the report was saved. Press **Enter** to close it.

After each run, the folder looks like this:

| Folder | What’s in it |
| --- | --- |
| `reports` | Two Excel files per run, named with the date and time: the open invoices report, and the ledger card as a table with how much of each invoice is still open. Both are attached to the email |
| `done` | The ledger files the report was made from, in a subfolder per run |
| `failed` | Files no report could be made from. A notice is emailed |
| `run.log` | A record of every run, useful for troubleshooting |

The files leave the main folder once they’re used, so the next run only reads new exports.

## Troubleshooting

Most problems show up as a message in the black window. Find it below.

| Message in the window | What to do |
| --- | --- |
| *Python 3.10 or newer was not found* (during setup) | Install Python again (Step 1) with **Add python.exe to PATH** ticked, then run install.bat again |
| *Settings problem: \[smtp\] password is empty* | Fill in the `password` line (Step 4) |
| *Settings problem: replace the example addresses* | Replace the `example.com` addresses in `to` and `from` with real ones |
| *No RTF files in C:\\Ledgers* | Save the exports in the folder set in `path`, as **.rtf** files |
| *the mail server refused the user name or password* | Use a Gmail app password, not the normal password. Create a new one if unsure (Step 4) |
| *Could not send the email* with another reason | Check the internet connection and the `host` and `port` lines. The report is still saved in `reports` |
| *No report could be made* | The file isn’t a Hashavshevet ledger card. Print it again as RTF, move it from `failed` back into the folder, and click the icon |

If the icon disappears, or the window closes straight away, run **install.bat** again: it repairs the installation and keeps the settings. To get a newer version, download the ZIP again (Step 2), extract it over the old folder, and run install.bat.
