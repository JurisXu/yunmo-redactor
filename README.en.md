# Yunmo Redactor

**Offline redaction assistant for Chinese legal documents.** Replaces names, companies, phone numbers and ID numbers with consistent pseudonyms across a set of related contracts (DOCX / TXT), with human confirmation of every entity before replacement. Amounts, ratios, dates and interest rates are kept by default. Word formatting is preserved, and an export check looks for residual sensitive text. The project workflow runs locally and never uploads files.

### [⬇ Download the latest release (v2.2.1)](https://github.com/JurisXu/yunmo-redactor/releases/latest)

- **Windows**: requires Python 3.12. Download *Source code (zip)* from the release, run `scripts\windows\install-dependencies.bat`, then `scripts\windows\run.bat`.
- **macOS**: download `YunmoRedactor-2.2.0-macOS.zip` from the release (unsigned trial; see [docs/macos.md](docs/macos.md)).

Automatic detection can miss things: always review output before sharing. Images, seals, attachments, document properties and hyperlink targets are not cleaned automatically.

The user interface is in Simplified Chinese. See the [Chinese README](README.md) and [docs/development.md](docs/development.md).

License: [PolyForm Noncommercial 1.0.0](LICENSE) — source-available; commercial use requires written permission. Third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
