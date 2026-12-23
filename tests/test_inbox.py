from find_opened_invoices.inbox import main
from rtf_builder import Row, build_card


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        FakeSMTP.login_as = (user, password)

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def _card(path):
    path.write_bytes(build_card([
        {"key": "900001", "name": "לקוח א", "rows": [Row("D", 1250, "10/10/26", ref="10001", doc_type="חל")]}
    ]))


def _settings(tmp_path, folder, to="a@test.co.il, b@test.co.il"):
    ini = tmp_path / "settings.ini"
    ini.write_text(
        f"[folder]\npath = {folder}\n[report]\ndefault_terms = שוטף+30\n"
        f"[email]\nto = {to}\n[smtp]\nhost = smtp.example.com\nuser = bot@test.co.il\npassword = 50%off\n",
        encoding="utf-8",
    )
    return ini


def _dirs(folder):
    return sorted(folder.iterdir()) if folder.exists() else []


def test_files_are_reported_moved_to_done_and_mailed(tmp_path, monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    FakeSMTP.sent = []
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    _card(inbox / "a.rtf")
    _card(inbox / "b.RTF")
    (inbox / "notes.csv").write_text("x\n", encoding="utf-8")

    assert main(["--config", str(_settings(tmp_path, inbox))]) == 0

    [batch] = _dirs(inbox / "done")
    assert sorted(p.name for p in batch.iterdir()) == ["a.rtf", "b.RTF"]
    report, ledger = (inbox / "reports" / f"{kind}_{batch.name}.xlsx" for kind in ("open_invoices", "ledger"))
    assert sorted(_dirs(inbox / "reports")) == sorted([report, ledger])
    assert (inbox / "notes.csv").exists()
    assert _dirs(inbox / "processing") == []

    [msg] = FakeSMTP.sent
    assert msg["To"] == "a@test.co.il, b@test.co.il"
    assert FakeSMTP.login_as == ("bot@test.co.il", "50%off")
    assert [a.get_filename() for a in msg.iter_attachments()] == [report.name, ledger.name]


def test_bad_file_goes_to_failed_with_notice(tmp_path, monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    FakeSMTP.sent = []
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "bad.rtf").write_text("not a ledger", encoding="utf-8")

    assert main(["--config", str(_settings(tmp_path, inbox))]) == 1

    [batch] = _dirs(inbox / "failed")
    assert [p.name for p in batch.iterdir()] == ["bad.rtf"]
    [msg] = FakeSMTP.sent
    assert "FAILED" in msg["Subject"] and list(msg.iter_attachments()) == []
    assert "No report could be made" in (inbox / "run.log").read_text(encoding="utf-8")


def test_empty_folder_and_no_recipients(tmp_path, monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    FakeSMTP.sent = []
    inbox = tmp_path / "inbox"

    assert main(["--config", str(_settings(tmp_path, inbox, to=""))]) == 1
    assert inbox.exists() and FakeSMTP.sent == []


def test_missing_settings_file(tmp_path):
    assert main(["--config", str(tmp_path / "nope.ini")]) == 3


def test_empty_password_or_example_addresses_stop_before_touching_files(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    _card(inbox / "a.rtf")
    ini = _settings(tmp_path, inbox)

    ini.write_text(ini.read_text(encoding="utf-8").replace("password = 50%off", "password ="), encoding="utf-8")
    assert main(["--config", str(ini)]) == 3

    assert main(["--config", str(_settings(tmp_path, inbox, to="collections@example.com"))]) == 3
    assert (inbox / "a.rtf").exists() and not (inbox / "done").exists()
