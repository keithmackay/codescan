extern "C" { fn synthetic_foreign(value: i32); }
unsafe fn inspect(value: i32) {
    unsafe { synthetic_foreign(value); }
}
