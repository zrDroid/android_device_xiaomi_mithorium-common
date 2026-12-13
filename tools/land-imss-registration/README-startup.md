# land/4.19: legacy IMS startup follow-up (opt-in)

Stacked on the exact combined output of #44. This fixes two startup protocol
mismatches without claiming that the modem now opens the IMS bearer. No default
build integration, tracking of IMS identity, property defaults, firmware,
CarrierConfig, or persistent modem provisioning is changed.

## Evidence and scope

- The patched runtime completes the legacy IMS Settings 0x21/0x36/0x50/0x53
  requests; a success response is not a registration indication. The pinned
  Qualcomm registration-manager IDL describes clearing test mode as initiating
  registration, not completing it. The exact user test with the separate
  Client Provisioning master and VoLTE bits at 1/1 plus a VoLTE toggle still did
  not result in working VoLTE. Do not write these bits at startup or add a new
  prerequisite on their configuration.
- IMS Settings 0x98 and IMS Application 0x33 returned
  INVALID_MESSAGE_ID (57) on the target firmware. The historical stack used
  unbound clients. Modern QCRIL still creates a working client and marks the
  endpoint operational after an unsuccessful binding attempt; it does not
  transform the result into a confirmed subscription. The two actual blob
  implementations in this branch retry up to ten times, with 500 ms sleeps, on
  transport success with QMI result FAILURE/error 57. Repeating an unknown
  command cannot bind a client. The draft returns through the existing
  **failure/unbound** path immediately for exactly that result at both
  callsites. Other result/transport paths keep their existing behavior.
  No binding is redirected, synthesized or attempted under another identity.
- QCRIL does probe supported messages (0x1e) and supported fields, but its
  current initialization unconditionally ends in the v02 startup getter
  0x90 at ELF callsite 0x136e3dc. The meta-table selector is likewise v02-only;
  changing the dialect flag cannot restore the removed handlers. By contrast
  the Qualcomm dual-dialect reference selects the legacy getter 0x54 for
  the legacy modem and feeds the actual client provisioning/WFC state to
  the cache. Restore the overlapping *read* path on primary QCRIL only:
  invoke the original GET, and retry once as a different, proven GET **only**
  after real transport success with QMI FAILURE/INVALID_MESSAGE_ID.
  Decode the exact pinned 188-byte legacy response, validate result/cause
  and WFC presence/value, and project only the real WFC boolean and known
  preference values into the 112-byte cache input. No service mask, modem
  capability, IMS registration, or VoLTE state is invented. Any other
  error, missing/unrepresentable WFC status, non-primary process, or native
  success retains the original response. 0x54 is an existing confirmed
  modem GET, not a startup SET.
- Both indication registrations already execute (IMSS 0x2a, IMSA 0x22).
  The IMSS request already carries legacy RegMgr and Client Provisioning
  flags; dropping other fields or rewriting the same requests without a
  decoded rejection is not justified. The modern IMSS indication consumer
  still cannot generically translate legacy client-provisioning indication
  0x55. That is a separate cache-refresh gap, not evidence that
  modem-side registration is refused. IMSA registration and service
  indications are observations only; their receipt does not start a bearer.
- The active subscription can use the modem default as evidenced by
  successful primary-only legacy reads/writes. Both clients sharing an
  endpoint or receiving an indication does not prove which subscription
  owns it. Do not disable other subscriptions, guess a legacy BIND ID,
  rewrite WDS/NAS bindings, or enable NAS voice-domain writes. Measured NAS
  preference already was PS_PREFERRED.
- The modem is DCM client; the AP daemon is DCM server. In the verified
  capture DCM 770 was locally announced on node 1 before and after the
  window, modem QRTR traffic was present, and no PDP_ACTIVATE for that
  port was seen. This does not prove the remote received the announcement
  or that no request existed outside the window. No source-supported basis
  to send APCS_COMPLETE 0x56 (an IDL name is not an implemented trigger),
  start IMS manually via WDS, or assert that WFC cache recovery fixes LTE DCM.

References:
[dual-dialect IMSS](https://github.com/David112x/android-vendor-qcom-proprietary-msm8937/blob/6566fa7/qcril-hal/modules/ims/src/qcril_qmi_imss.cpp#L137-L187),
[endpoint lifecycle](https://github.com/David112x/android-vendor-qcom-proprietary-msm8937/blob/6566fa7/qcril-hal/modules/qmi/src/ModemEndPointModule.cpp#L323-L340),
[legacy/modern wire fields](https://github.com/David112x/android-vendor-qcom-proprietary-msm8937/blob/6566fa7/ims-ship/qmi/ip_multimedia_subsystem_settings_v01.c),
[registration test mode](https://github.com/David112x/android-vendor-qcom-proprietary-msm8937/blob/6566fa7/ims-ship/qmi/ip_multimedia_subsystem_settings_v01.h#L1316-L1324).

## Preserve the existing service mask

The shared cache handler at 0x136eb68–0x136eb84 writes both the validity
byte (cache +0xa4) and the mask (cache +0xa8), even if the modem response
has no valid mask. Projecting WFC fields alone would clear both. A marker
in padding byte +0x17, absent from the pinned 0x90 IDL and zeroed by the
native caller before decoding, marks only a validated legacy projection.
The mask gate additionally verifies the saved return address of the
startup cache call (0x136e5ec). Only when both match does it jump over
the two stores, under the existing lock. Native 0x90 replies, including
an absent mask, and all other callers retain native behavior. WFC
conversion, unlocking and notifications continue on the original path.

## Offline reproduction

Use the existing #44 generator to produce the combined input, then:
```sh
python3 patch-imss-startup.py combined.so libqmiservices.so startup.so
python3 test-startup.py combined.so libqmiservices.so
```

Output SHA-256:
`59a89f5a32d41568ba228ad13d2a635c1762b85bd1a8a0cccaeef2ae9297f778`.
No vendor binary is committed, no default build wiring; the ADB helper is explicitly opt-in.
The generator needs Python standard library only; regenerating the checked-in
machine code needs Keystone and offline execution tests need Unicorn.
Only four original instruction sites and the already-present #44 RX
segment's size are changed; the extension stays inside the same RX page.
Prior #44 registration and status gate bytes are unchanged.

Tests pin both IDL response descriptors, verify untouched regions, exercise
the exact relocated AArch64 callsites, retain valid modern behavior and
failure paths, disallow false success for absent settings, preserve the existing mask and validity on a legacy projection (and
update both normally on a genuine 0x90 response), preserve unknown mode semantics, and exercise both real BIND terminal and retry destinations.
The #44 suite also passed against its unchanged inputs. No device build or
test. Before treating this as the VoLTE solution, the ordinary integrated
test must show modem DCM activation, completed WWAN IMS registration and a
real normal LTE voice call, plus preserved GSM/SMS/data behavior.
