/*
 * Bug Zoo: deadline miss.
 *
 * control_loop (prio 20) runs every 5 ms, does 1 ms of work and must finish
 * within its 5 ms period.
 * telemetry_logger wakes every 50 ms and burns 8 ms of CPU.
 *
 * BUG   (default): the logger runs at prio 25, above the control loop, so every
 *       burst delays the loop by up to 8 ms and it misses deadlines.
 * FIXED (-DKTD_FIXED): the logger runs at prio 10 (rate-monotonic order: the
 *       shorter period gets the higher priority). The loop never misses.
 */
#include "../common/ktd_common.h"

#define CONTROL_PRIO 20
#ifdef KTD_FIXED
#define LOGGER_PRIO 10
#else
#define LOGGER_PRIO 25
#endif

#define CONTROL_PERIOD_NS (5 * KTD_NS_PER_MS)
#define CONTROL_WORK_NS (1 * KTD_NS_PER_MS)
#define CONTROL_CYCLES 60

#define LOGGER_PERIOD_NS (50 * KTD_NS_PER_MS)
#define LOGGER_WORK_NS (8 * KTD_NS_PER_MS)
#define LOGGER_BURSTS 6

static int64_t g_start_ns;

static void *control_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("control_loop", CONTROL_PRIO);
    ktd_mark("period|name=control_loop|period_us=%lld|deadline_us=%lld",
             (long long)(CONTROL_PERIOD_NS / KTD_NS_PER_US),
             (long long)(CONTROL_PERIOD_NS / KTD_NS_PER_US));

    for (int seq = 0; seq < CONTROL_CYCLES; seq++) {
        ktd_sleep_until_ns(g_start_ns + seq * CONTROL_PERIOD_NS);
        ktd_mark("cycle_start|name=control_loop|seq=%d", seq);
        ktd_spin_ns(CONTROL_WORK_NS);
        ktd_mark("cycle_end|name=control_loop|seq=%d", seq);
    }
    return NULL;
}

static void *logger_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("telemetry_logger", LOGGER_PRIO);
    for (int i = 0; i < LOGGER_BURSTS; i++) {
        /* Offset by 2 ms so bursts land in the middle of control cycles. */
        ktd_sleep_until_ns(g_start_ns + 2 * KTD_NS_PER_MS + i * LOGGER_PERIOD_NS);
        ktd_mark("work_begin");
        ktd_spin_ns(LOGGER_WORK_NS);
        ktd_mark("work_end");
    }
    return NULL;
}

int main(void)
{
    pthread_t control, logger;

    ktd_main_begin();
    ktd_trace_start();
    ktd_mark("scenario|name=deadline_miss|variant=%s",
#ifdef KTD_FIXED
             "fixed"
#else
             "bug"
#endif
    );

    g_start_ns = ktd_now_ns() + 10 * KTD_NS_PER_MS;
    control = ktd_spawn(control_thread, NULL, CONTROL_PRIO);
    logger = ktd_spawn(logger_thread, NULL, LOGGER_PRIO);

    pthread_join(control, NULL);
    pthread_join(logger, NULL);

    ktd_trace_stop();
    printf("deadline_miss done\n");
    return EXIT_SUCCESS;
}
