// Minimal header-only test harness for the host-side gauge_core tests.
// Each test/*.cpp file includes this once and becomes its own executable
// (built and run by tools/run_native_tests.py). Exit code 0 = all passed.
//
//   TEST(name) { CHECK(cond); CHECK_EQ(a, b); CHECK_NEAR(a, b, tol); }
#ifndef TINY_TEST_H
#define TINY_TEST_H

#include <math.h>
#include <stdio.h>

namespace tiny_test {

typedef void (*TestFn)();

struct Registry {
    static constexpr int kMax = 256;
    const char* names[kMax];
    TestFn fns[kMax];
    int count = 0;
    int failures = 0;      // failed checks in the current test
    long checks = 0;       // total checks run
    static Registry& get() {
        static Registry r;
        return r;
    }
};

struct Registrar {
    Registrar(const char* name, TestFn fn) {
        Registry& r = Registry::get();
        if (r.count < Registry::kMax) {
            r.names[r.count] = name;
            r.fns[r.count] = fn;
            ++r.count;
        }
    }
};

inline bool report(bool ok, const char* file, int line, const char* expr) {
    Registry& r = Registry::get();
    ++r.checks;
    if (!ok) {
        ++r.failures;
        if (r.failures <= 20) printf("    FAIL %s:%d: %s\n", file, line, expr);
    }
    return ok;
}

}  // namespace tiny_test

#define TT_CAT2(a, b) a##b
#define TT_CAT(a, b) TT_CAT2(a, b)

#define TEST(name)                                                              \
    static void name();                                                         \
    static tiny_test::Registrar TT_CAT(tt_reg_, name)(#name, &name);            \
    static void name()

#define CHECK(cond) tiny_test::report((cond) ? true : false, __FILE__, __LINE__, #cond)

#define CHECK_EQ(a, b)                                                                \
    do {                                                                              \
        const long long tt_a = (long long)(a), tt_b = (long long)(b);                 \
        if (!tiny_test::report(tt_a == tt_b, __FILE__, __LINE__, #a " == " #b))      \
            printf("         got %lld vs %lld\n", tt_a, tt_b);                        \
    } while (0)

#define CHECK_NEAR(a, b, tol)                                                             \
    do {                                                                                  \
        const double tt_a = (double)(a), tt_b = (double)(b);                              \
        if (!tiny_test::report(fabs(tt_a - tt_b) <= (tol), __FILE__, __LINE__,            \
                               #a " ~= " #b))                                             \
            printf("         got %.9g vs %.9g (tol %g)\n", tt_a, tt_b, (double)(tol));    \
    } while (0)

int main() {
    tiny_test::Registry& r = tiny_test::Registry::get();
    int failed_tests = 0;
    for (int i = 0; i < r.count; ++i) {
        r.failures = 0;
        r.fns[i]();
        printf("  %s %s\n", r.failures ? "FAIL" : "ok  ", r.names[i]);
        if (r.failures) ++failed_tests;
    }
    printf("  %d/%d tests passed, %ld checks\n", r.count - failed_tests, r.count, r.checks);
    return failed_tests ? 1 : 0;
}

#endif  // TINY_TEST_H
