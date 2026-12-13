/*
 * Position-independent, AArch64. Starts at 0x1c87f30 in the pinned RIL.
 * Enter only from qcril_qmi_imss_request_set_ims_registration_v02.
 * x0 = modern request, w1 = original pending ID, x2 = existing std::function.
 */
stp x29, x30, [sp, #-304]!
mov x29, sp
stp x0, x1, [sp, #16]
str x2, [sp, #32]
bl 0x1c65710                 // qmi_ril_get_process_instance_id@plt
cbnz w0, modern
adr x0, sim_property
add x1, sp, #40
mov x2, xzr
bl 0x1c65410                 // property_get@plt, read only
cmp w0, #13
b.ne modern
add x0, sp, #40
adr x1, primary_single_sim
mov w2, #13
bl 0x1c653a0                 // memcmp@plt
cbnz w0, modern
ldr x9, [sp, #16]
ldrb w8, [x9, #48]           // ims_service_enabled: validated by original caller
eor w8, w8, #1               // legacy IMS test mode has inverted polarity
add x1, sp, #40
mov x9, x1
mov w10, #33
zero:
str xzr, [x9], #8
subs w10, w10, #1
b.ne zero
mov w9, #1
strb w9, [x1, #261]          // sole valid field: 0x12, IMS test mode
strb w8, [x1, #262]
mov w0, #0x21
mov w2, #264
mov w3, #16
ldr x4, [sp, #32]            // same callback object, copied by the native async path
ldr w5, [sp, #24]            // same cookie (zero-extended like the modern helper)
bl 0x1c76d40                 // qmi_client_imss_send_async@plt
cmp w0, #0
mov w8, #2                   // same immediate transport failure mapping as original
csel w0, wzr, w8, eq
ldp x29, x30, [sp], #304
ret
modern:
ldp x0, x1, [sp, #16]
ldr x2, [sp, #32]
ldp x29, x30, [sp], #304
b 0x1c76e60                  // original common helper; other cases untouched
sim_property:
.asciz "gsm.sim.state"
primary_single_sim:
.ascii "LOADED,ABSENT"
