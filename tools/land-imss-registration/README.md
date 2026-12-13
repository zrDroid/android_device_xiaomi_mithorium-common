# land/4.19: Legacy IMSS registration enable/disable (draft, opt-in)

## Scope and evidence

On the current primary single-SIM run, SIM LOADED preceded QTI
`REQUEST_IMS_REG_STATE_CHANGE` (SUB0, enable) and both IMSS callbacks returned
QMI 57 / RIL error 40. The later data call used the Internet APN, not IMS;
the test call fell back to GSM. The matching read-only test confirmed that
Legacy IMSS reads work and that the configured VoLTE switch is already on;
IMSA nevertheless showed no registration. This draft corrects the
registration enable/disable command, not the complete VoLTE stack.

The narrow gate replaces only the call in the pinned
`qcril_qmi_imss_request_set_ims_registration_v02` at VA/file offset
`0x1365890`. It selects the legacy RegMgr SET only for QCRIL0 and the
existing read-only SIM state `LOADED,ABSENT`. If the property cannot be read,
isn't exactly that value, or the caller is another QCRIL instance, the
original path runs. No properties are created or written. This guard is not
a claim about DSDS or the physical slot and must not be used as one.

The [reference legacy handler](https://github.com/David112x/android_vendor_qcom_proprietary/blob/e803f9f676569bf7a1b3fab8e5c1cf8e06eb8ba1/qcril-hal/modules/ims/src/deprecated/qcril_qmi_imss.cpp#L237-L315)
uses RegMgr `0x0021`, test-mode TLV `0x12` with inverted polarity. The pinned
request structure is 264 bytes; only offsets 261 (valid) and 262 (value)
are populated. In particular P-CSCF fields stay absent. The registration
callsite already constructs a valid Boolean (AArch64 `cset`); the shared
helper and mixed capability calls are not redirected. The pinned legacy and
modern SET reply structures are both 16 bytes with identical descriptors.
The normal QCRIL async endpoint still sends and decodes each request using
its real ID, and the original registration callback and pending cookie are
unchanged. That callback does not use its message-ID argument to select a
handler. The existing failure mapping for immediate send rejection is
preserved. The gate does not generate a completion, reinterpret a modem
failure as success, or publish a registration/status indication.

The new gate occupies 203 bytes of zero padding at the end of the pinned
RX LOAD's final 4 KiB page. The two size fields grow only within that page;
no symbol, relocation, mapping flags, file size, or other code changes.
This is binary-specific and must not be rebased by changing only the hashes.
No source-equivalent QCRIL provider is assumed. The shared
`SET_SERVICE_STATUS` and radio-config calls, IMSA, BINDs, radio services, and
all other data/voice/SMS behavior are untouched. The mixed capability request
can still fail, so successful VoLTE is not a claim of this PR.

## Optional preparation for a later approved test build

Nothing is enabled by merging these review-only files. No vendor binary
is tracked in this PR. From the Android source root, for a **land-only
test build** and only after review, generate a separate output:

```sh
tool=device/xiaomi/mithorium-common/tools/land-imss-registration
v=vendor/xiaomi/mithorium-common-4.19/proprietary/vendor/lib64
python3 "$tool/patch-imss-registration.py" \
  "$v/libril-qc-hal-qmi.so" "$v/libqmiservices.so" /tmp/land-ril-legacy-imss.so
```

A later authorized build can stage that one output in place of
`libril-qc-hal-qmi.so` in a disposable land build checkout; restore the
original file afterwards. Do not stage it into a shared checkout while
building another product. The output path must not already exist. Output
SHA-256: `7b823fdfa39283e8f36e4d70decd31f061785888d70aba5d8ee5705a4dd7781d`.

## Offline verification and later runtime acceptance

`python3 test-gate.py <stock-RIL> <stock-IDL>` with Keystone and Unicorn
installed for the reviewer (neither is a ROM or application dependency).
The test independently assembles the gate, reads the actual IDL descriptor
tables, verifies the precise ELF diff and input/output hash gates, and
emulates both polarities, immediate send failures, argument preservation and
guard fallback on the exact emitted AArch64 bytes. Firmware execution,
SELinux/property visibility at the request instant, the native transport and
modem acceptance are **not** emulated. No ROM build, direct live modem
write, flash or merge was done.

On a later approved test build: first verify the gate is eligible when
`turnOnIms` runs and check the actual registration SET result, then look for
an IMS PDN, independently confirmed LTE IMS status and an LTE call.
Exercise off/on and verify that the unsupported mixed capability transaction
is not reported as successful. Verify GSM fallback, SMS and ordinary LTE
data are unchanged. Revert by restoring the original ELF if the guard or
legacy command does not behave as expected; do not relax SELinux.
