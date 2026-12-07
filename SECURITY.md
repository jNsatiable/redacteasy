# Security policy

redacteasy runs entirely on your computer and has no network code of its own. The one-time setup downloads
its Python libraries from pypi.org.

## Reporting a vulnerability

Please use GitHub's private reporting: open the **Security** tab of this repository and choose
**Report a vulnerability**. Please do not post details in a public issue, and **never attach a screenshot that
still shows real client or personal information**.

## What counts

- A way for a crafted image or rules file to run code or write outside the intended folders.
- Anything that makes the app send data over the network.
- Anything that saves an unredacted original somewhere the user did not expect.

## What does not count

redacteasy uses OCR, which can miss or misread text. A missed word is a bug worth reporting as a normal
[issue](https://github.com/jNsatiable/redacteasy/issues) (describe the text, don't attach it), but it is not a
security vulnerability. Always check the result before you share a picture.
