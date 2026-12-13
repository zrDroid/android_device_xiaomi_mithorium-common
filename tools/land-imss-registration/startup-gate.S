/*
 * Opt-in for the SHA-256-pinned land RIL. Assembled at 0x1d50400.
 * All QMI accesses stay on the original endpoints.
 */
.org 0
legacy_init_get:
    stp x29, x30, [sp, #-256]!
    mov x29, sp
    str x19, [sp, #16]
    mov x19, x3
    bl 0x1c76d00                 // original send: 0x90, original buffers
    cbnz w0, exit_get             // transport failure: never retry/mask
    ldp w8, w9, [x19]
    cmp w8, #1                    // QMI_RESULT_FAILURE
    b.ne exit_get
    cmp w9, #57                   // QMI_ERR_INVALID_MESSAGE_ID
    b.ne exit_get
    bl 0x1c65710                 // qmi_ril_get_process_instance_id()
    cbnz w0, unchanged            // never project the default onto QCRIL1
    add x3, sp, #32
    mov x9, #12
zero_legacy:
    stp xzr, xzr, [x3], #16
    subs x9, x9, #1
    b.ne zero_legacy
    add x3, sp, #32
    mov w0, #0x54                 // GET_CLIENT_PROVISIONING_CONFIG
    mov x1, xzr
    mov w2, wzr
    mov w4, #188                  // actual pinned C buffer size
    bl 0x1c76d00
    cbnz w0, unchanged
    add x3, sp, #32
    ldp w8, w9, [x3]
    orr w8, w8, w9
    cbnz w8, unchanged
    ldrb w8, [x3, #8]            // settings_resp_valid
    cbz w8, settings_ok
    cmp w8, #1
    b.ne unchanged
    ldr w8, [x3, #12]
    cbnz w8, unchanged
settings_ok:
    ldrb w8, [x3, #0x1a]         // legacy wifi_call_valid
    cmp w8, #1
    b.ne unchanged               // do not manufacture a boolean from absence
    ldr w9, [x3, #0x1c]          // legacy WFC enum ON=1, OFF=2
    sub w9, w9, #1
    cmp w9, #1
    b.hi unchanged
    eor w9, w9, #1               // 1->true, 2->false
    mov x10, x19
    mov x11, #7                  // 112-byte modern response
zero_modern:
    stp xzr, xzr, [x10], #16
    subs x11, x11, #1
    b.ne zero_modern
    mov w8, #1
    strb w8, [x19, #0x20]        // modern wifi_calling_enabled_valid
    strb w9, [x19, #0x21]
    mov w10, #0xa5
    strb w10, [x19, #0x17]       // private C padding, not a modem field
    ldrb w9, [x3, #0x22]         // legacy wifi_call_preference_valid
    cmp w9, #1
    b.ne unchanged
    ldr w9, [x3, #0x24]
    cmp w9, #1
    b.eq prefer_wifi
    cmp w9, #2
    b.eq only_wifi
    cmp w9, #3
    b.ne unchanged
    mov w9, #1                   // cellular preferred
    b set_pref
prefer_wifi:
    mov w9, #2
    b set_pref
only_wifi:
    mov w9, #3
set_pref:
    strb w8, [x19, #0x22]        // modern call_mode_preference_valid
    str w9, [x19, #0x24]
    // Never set validity for service-mask/network/IMS registration flags.
unchanged:
    mov w0, wzr                  // original 0 was QMI transport, not result
exit_get:
    ldr x19, [sp, #16]
    ldp x29, x30, [sp], #256
    ret

.org 0x180
imsa_bind_failure:
    ldr w8, [sp, #0x50]          // native transport
    cbnz w8, imsa_retry
    ldp w8, w9, [x29, #-0x18]    // QMI aggregate {result,error}
    cmp w8, #1
    b.ne imsa_retry
    cmp w9, #57
    b.eq imsa_refused
imsa_retry:
    b 0x10bb5c4
imsa_refused:
    b 0x10bb5b4                  // existing false/unbound path; not success

.org 0x1c0
imss_bind_failure:
    ldr w8, [sp, #0x48]
    cbnz w8, imss_retry
    ldp w8, w9, [x29, #-0x20]
    cmp w8, #1
    b.ne imss_retry
    cmp w9, #57
    b.eq imss_refused
imss_retry:
    b 0x10bbb9c
imss_refused:
    b 0x10bbb88                  // existing false/unbound path


.org 0x200
cache_mask_gate:
    ldur x8, [x29, #-8]          // displaced instruction: response pointer
    ldrb w9, [x8, #0x17]         // zeroed by native GET before QMI decode
    cmp w9, #0xa5
    b.ne native_mask_store
    ldr x9, [x29, #8]           // original caller return address
    adrp x10, #0x136e000
    add x10, x10, #0x5ec
    cmp x9, x10
    b.ne native_mask_store
    b 0x136eb88                  // skip only the two service-mask stores
native_mask_store:
    b 0x136eb6c
