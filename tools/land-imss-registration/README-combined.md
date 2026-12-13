# land/4.19: combined registration + Legacy SET_SERVICE_STATUS test

The registration-only patch from #44 is unchanged. The live test on
Dec 13 returned QMI 0 / RIL 0 for both registration off and on. The
separate capability request still returned QMI 57. This follow-up
does not claim that either successful operation alone yields VoLTE.

## What changes

Only the two SET_SERVICE_STATUS send callsites (direct and after optional NAS
voice-domain preference) of the pinned ELF are intercepted. The same
QCRIL0 and `LOADED,ABSENT` gate applies as in the registration patch;
the existing path handles everything out of scope. The pinned encoder
and caller definitions populate at most VoLTE, video, WFC and UT; requests
with other fields or invalid Boolean encodings are **not** translated.
An absent field stays absent (not "off"). The Legacy SMS fields are not
changed: the active capability handler does not send an SMS-setting field.

| Group | Legacy SET | Conversion |
|---|---|---|
| UT | 0x0050, TLV 0x10 | Invert enabled into disable_ut. Leave UT APNs and IP policy untouched. |
| WFC | 0x0053, TLV 0x14 | Legacy 32-bit enum: ON=1, OFF=2. Leave carrier provisioning and preferences untouched. |
| Cellular voice and VT | 0x0036, TLV 0x12/0x10 | Translate both together in QIPCALL. Leave the cellular-data switch untouched. |

The Qualcomm source includes `disable_ut` in the legacy SET request as well
as the GET and indication. This was previously overlooked; the actual
pinned IDL confirms its request offset and one-byte wire type.
References: [Legacy Qualcomm IDL](https://github.com/David112x/android_vendor_qcom_proprietary/blob/e803f9f676569bf7a1b3fab8e5c1cf8e06eb8ba1/ims-ship/qmi/ip_multimedia_subsystem_settings_v01.c#L941-L966)
and [modern capability handler](https://github.com/David112x/android_vendor_qcom_proprietary/blob/e803f9f676569bf7a1b3fab8e5c1cf8e06eb8ba1/qcril-hal/modules/ims/src/qcril_qmi_imss_v02.cpp#L179-L257).

Each group, if requested, is sent in that order over the existing typed
IMSS endpoint. The original synchronous helper uses a 500 ms QMI timeout
per operation (at most three waits, plus framework scheduling). There are
no new clients, timers, retries, or callbacks. The native status
completion receives the mapped modem outcome once, with the original
pending ID; it retains the existing NAS voice-domain handling. The
outer handler's return value means the request was handled, not that
the modem succeeded. The log tag `LandImssCompat` shows actual result,
transport code, QMI error and optional settings error per attempted group.
Missing or contradictory results cannot become success. At the first
failure or loss of the primary context, later steps are not sent. Successful
earlier settings can remain applied: the old modem provides no transaction
or safe rollback across the three groups.

The existing registration bytes are unchanged. The status gate adds one
RX page (791 bytes used); the expanded ELF program-header table goes in
previously zero read-only padding. Old segment addresses, GNU_STACK, RELRO,
dynamic metadata, the QMI libraries, and ordinary voice/SMS/data code stay
unchanged. See Android's
[ELF loader](https://android.googlesource.com/platform/bionic/+/main/linker/linker_phdr.cpp)
for its e_phoff/PT_PHDR checks. The patcher refuses changed ELF/IDL or gate
bytes and accepts either pristine RIL or the exact registration-only output.

## Optional temporary ADB test

On the Linux host, unzip the kit, enter the directory, and use already
authorized root ADB with SELinux Enforcing on land. Do not run during a call
or rely on the phone for emergency communication while testing.

```bash
sha256sum -c SHA256SUMS
bash adb-test-combined.sh apply
adb logcat -v threadtime -s LandImssCompat RILQ QImsService | tee land-ims-combined.txt
```

The test helper verifies the patch hash, mounts the candidate over the
currently selected RIL in init's mount namespace, restarts **only** primary
QCRIL, and checks its new executable mapping. It does not remount partitions,
change SELinux policy/mode, activate an MBN, or issue direct QMI commands.
If verification fails it attempts to restore the prior layer immediately.
Only after `COMBINED PATCH LOADED OK`, use the normal VoLTE controls and make
a normal test call. An accepted SET is not a registration: check the real
IMS state, that voice works in both directions, and that LTE is retained.
Check ordinary GSM fallback, SMS and data too. To pop just this test layer:

```bash
bash adb-test-combined.sh rollback
```

If the primary process is no longer available or rollback fails, reboot
normally; that clears all temporary mounts. Do not stack another combined
layer. To generate only the image offline (no ADB), run
`python3 patch-imss-combined.py <ril.so> <libqmiservices.so> <new-output.so>`.

Offline verification: `python3 test-combined.py <stock-RIL> <stock-IDL>`
requires Keystone and Unicorn only for the reviewer. The tests validate
actual IDL tables and ELF scope, both pinned callsites, all values in the
observed capability bundle, stage ordering, one completion, true modem and
transport failure including timeout, and fail-closed routing. This does
not verify live Bionic loading, firmware acceptance of UT/WFC/QIPCALL,
or LTE IMS. No ROM build, flash, merge, or direct live QMI writes were done.
