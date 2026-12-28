#include "coverage.h"
#include "tinyexpr.h"

int main(void)
{
    volatile double r;
    int err;

    cov_platform_init();
    cov_init();

    r = te_interp("1+2*3", &err);
    r = te_interp("sqrt(16)+2^3", &err);
    r = te_interp("(5+5)*(3-1)", &err);
    r = te_interp("sin(0)+cos(0)", &err);
    r = te_interp("2 +", &err);          /* absichtlich fehlerhaft */
    (void)r;

    while (1) {
        if (cov_poll()) {
            break;
        }
    }
    while (1) { }
}
