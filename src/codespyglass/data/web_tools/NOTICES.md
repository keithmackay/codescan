# Optional website tool notices

The runtime downloads these unmodified tools only during explicit preparation:

- **Lighthouse 13.7.0**, Copyright Google LLC, Apache License 2.0. Original license: `licenses/Lighthouse-LICENSE.txt`; source and project: <https://github.com/GoogleChrome/lighthouse>.
- **axe-core 4.14.1**, Copyright Deque Systems, Inc., Mozilla Public License 2.0. Original license: `licenses/axe-core-LICENSE.txt`; bundled third-party notices: `licenses/axe-core-THIRD-PARTY.txt`; source: <https://github.com/dequelabs/axe-core>.
- **Playwright 1.65.2**, Copyright Microsoft Corporation, Apache License 2.0. Original license and notice: `licenses/Playwright-LICENSE.txt` and `licenses/Playwright-NOTICE.txt`; source: <https://github.com/microsoft/playwright>.
- **Chromium / Chrome for Testing**, locked Playwright revision 1255 / browser 159.0.8154.6. Chromium uses a BSD-style license and additional third-party licenses. Primary source/license: <https://chromium.googlesource.com/chromium/src/+/refs/heads/main/LICENSE>; Chrome for Testing: <https://github.com/GoogleChromeLabs/chrome-for-testing>. Keep the downloaded browser’s license files and third-party credits with that distribution. These browser implementation files are not bundled in CodeSpyglass’s Python wheel.

The JavaScript package lock records exact versions and integrity digests for the complete installed dependency tree. Dependencies have their own license terms; retain every installed package’s LICENSE/NOTICE files and the browser distribution’s notices. These copied direct-tool notices do not replace transitive notices or establish a whole-distribution licensing review. The wheel contains the runner, dependency declarations/lock, tests, documentation and notices; it does not redistribute the downloaded `node_modules` or browser binaries. No downloaded third-party source is modified.
