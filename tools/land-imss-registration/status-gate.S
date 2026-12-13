/*
 * AArch64 at 0x1d50000. Enter only from the two pinned SET_SERVICE_STATUS
 * callsites (direct and after optional NAS-domain callback).
 * x0 = v02 request, w1 = original pending cookie, x2 = original std::function.
 */
stp x29, x30, [sp, #-256]!
mov x29, sp
stp x19, x20, [sp, #16]
stp x21, x22, [sp, #32]
stp x23, x24, [sp, #48]
mov x19, x0
mov w20, w1
mov x21, x2
bl eligible
cbz w0, modern

// Exact callsites construct only these four Boolean fields. Do not silently
// accept any other populated modern field, nor a non-Boolean encoding.
mov w22, wzr
mov w8, wzr
validate:
ldrb w9, [x19, w8, uxtw]
cmp w8, #4
b.lo pair_byte
sub w10, w8, #16
cmp w10, #2
b.lo pair_byte
sub w10, w8, #49
cmp w10, #2
b.lo pair_byte
cbnz w9, modern
b next_byte
pair_byte:
cmp w9, #1
b.hi modern
orr w22, w22, w9
next_byte:
add w8, w8, #1
cmp w8, #96
b.lo validate
cbz w22, modern
ldrb w8, [x19, #0]
ldrb w9, [x19, #2]
orr w22, w8, w9
ldrb w8, [x19, #16]
orr w22, w22, w8, lsl #1
ldrb w8, [x19, #49]
orr w22, w22, w8, lsl #2
cbz w22, modern

// Send UT, WFC, then QIPCALL. If an earlier group is rejected, do not
// change cellular voice/VT. There is no pretend transaction rollback.
tbz w22, #2, no_ut
bl clear_request
ldrb w8, [x19, #50]
eor w8, w8, #1               // legacy disable_ut is inverted
mov w9, #1
strb w9, [sp, #64]
strb w8, [sp, #65]
mov w23, #0x50
mov w24, #148
bl send_stage
cbnz w0, finish
no_ut:
tbz w22, #1, no_wfc
bl clear_request
ldrb w8, [x19, #17]
mov w9, #2
sub w8, w9, w8               // legacy WFC enum: OFF=2, ON=1
mov w9, #1
strb w9, [sp, #72]           // request offset 8, wifi_call_valid
str w8, [sp, #76]            // request offset 12, 4-byte enum
mov w23, #0x53
mov w24, #172
bl send_stage
cbnz w0, finish
no_wfc:
tbz w22, #0, check_final
bl clear_request
ldrh w8, [x19, #0]
ldrh w9, [x19, #2]
strh w8, [sp, #68]           // request offsets 4/5: VoLTE
strh w9, [sp, #64]           // request offsets 0/1: VT
mov w23, #0x36
mov w24, #84
bl send_stage
cbnz w0, finish
check_final:
bl eligible
cmp w0, #1
mov w8, #2
csel w0, wzr, w8, eq

finish:
mov w1, w0                  // real mapped RIL_Errno (or transport failure)
uxth w0, w20                // original SET_SERVICE_STATUS pending request ID
bl 0x1c76e70                 // native completion, includes stock NAS cleanup
mov w0, wzr                 // request handled; outer caller must not reply again
ldp x23, x24, [sp, #48]
ldp x21, x22, [sp, #32]
ldp x19, x20, [sp, #16]
ldp x29, x30, [sp], #256
ret
modern:
mov x0, x19
mov w1, w20
mov x2, x21
ldp x23, x24, [sp, #48]
ldp x21, x22, [sp, #32]
ldp x19, x20, [sp, #16]
ldp x29, x30, [sp], #256
b 0x1c76e60

clear_request:
add x8, sp, #64
mov w9, #11
clear_loop:
stp xzr, xzr, [x8], #16
subs w9, w9, #1
b.ne clear_loop
ret

eligible:
stp x29, x30, [sp, #-112]!
mov x29, sp
bl 0x1c65710                 // process instance
cbnz w0, not_eligible
adr x0, sim_property
add x1, sp, #16
mov x2, xzr
bl 0x1c65410                 // property_get
cmp w0, #13
b.ne not_eligible
add x0, sp, #16
adr x1, primary_only
mov w2, #13
bl 0x1c653a0                 // memcmp
cmp w0, #0
cset w0, eq
b end_eligible
not_eligible:
mov w0, wzr
end_eligible:
ldp x29, x30, [sp], #112
ret

send_stage:
stp x29, x30, [sp, #-32]!
mov x29, sp
bl eligible                  // do not send a later group after SIM state changes
cbz w0, stage_failure
// Parent stack: request at +64, response at +240. Initialize to failure
// before the QMI decoder, so an absent response cannot appear successful.
add x1, sp, #96
add x3, sp, #272
mov w8, #-1
stp w8, w8, [x3]
str xzr, [x3, #8]
mov w0, w23
mov w2, w24
mov w4, #16
bl 0x1c76d00                 // pinned native IMSS sync, 500 ms per request
str w0, [sp, #16]
mov w3, w23
mov w4, w0
add x10, sp, #272
ldp w5, w6, [x10]
ldrb w8, [sp, #280]
ldr w7, [sp, #284]
cmp w8, #1
csinv w7, w7, wzr, eq         // -1 when optional settings response is absent
mov w0, #4
adr x1, log_tag
adr x2, log_fmt
bl 0x1c79970                 // __android_log_print
ldr w8, [sp, #16]
cbnz w8, stage_failure
add x10, sp, #272
ldp w8, w9, [x10]
orr w8, w8, w9
cbnz w8, stage_qmi_failure
ldrb w8, [sp, #280]
cbz w8, stage_success
cmp w8, #1
b.ne stage_failure
ldr w9, [sp, #284]
cbnz w9, stage_failure        // inconsistent success + settings-specific failure
stage_success:
mov w0, wzr
b stage_finish
stage_qmi_failure:
mov w0, wzr
add x1, sp, #272
bl 0x1c66d30                 // original QMI -> RIL error conversion
cmp w0, #0
mov w8, #2
csel w0, w8, w0, eq           // never turn a failed operation into success
b stage_finish
stage_failure:
mov w0, #2
stage_finish:
ldp x29, x30, [sp], #32
ret
sim_property:
.asciz "gsm.sim.state"
primary_only:
.ascii "LOADED,ABSENT"
log_tag:
.asciz "LandImssCompat"
log_fmt:
.asciz "SET_SERVICE_STATUS stage=0x%x transport=%d result=%d qmi=%d settings_resp=%d"
