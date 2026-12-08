/*
 * Bug Zoo: priority inversion.
 *
 * Three threads share resource "A" on one CPU:
 *   low  (prio 10) takes A and works 5 ms
 *   high (prio 30) wakes 1 ms later and needs A -> blocks
 *   mid  (prio 20) wakes 2 ms later and burns 30 ms of CPU, never touching A
 *
 * BUG   (default): A is a POSIX semaphore. Semaphores have no owner, so the kernel
 *       cannot boost "low". "mid" preempts "low" and "high" waits ~33 ms.
 * FIXED (-DKTD_FIXED): A is a mutex with PTHREAD_PRIO_INHERIT (the QNX default for
 *       mutexes). "low" inherits priority 30 while holding A, "mid" cannot preempt it,
 *       and "high" waits only for the rest of low's critical section.
 */
#include "../common/ktd_common.h"
#include <semaphore.h>

#define ITERATIONS 5
#define ITER_PERIOD_NS (50 * KTD_NS_PER_MS)

#define PRIO_LOW 10
#define PRIO_MID 20
#define PRIO_HIGH 30

#ifdef KTD_FIXED
static pthread_mutex_t lock_a;
#else
static sem_t lock_a;
#endif

static int64_t g_start_ns;

static void lock_init(void)
{
#ifdef KTD_FIXED
    pthread_mutexattr_t attr;
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT);
    pthread_mutex_init(&lock_a, &attr);
    pthread_mutexattr_destroy(&attr);
#else
    sem_init(&lock_a, 0, 1);
#endif
}

static void lock_take(void)
{
    ktd_mark("lock_wait|res=A");
#ifdef KTD_FIXED
    pthread_mutex_lock(&lock_a);
#else
    while (sem_wait(&lock_a) == -1 && errno == EINTR) {
    }
#endif
    ktd_mark("lock_acquired|res=A");
}

static void lock_give(void)
{
    ktd_mark("lock_released|res=A");
#ifdef KTD_FIXED
    pthread_mutex_unlock(&lock_a);
#else
    sem_post(&lock_a);
#endif
}

static void *low_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("low_logger", PRIO_LOW);
    for (int i = 0; i < ITERATIONS; i++) {
        ktd_sleep_until_ns(g_start_ns + i * ITER_PERIOD_NS);
        lock_take();
        ktd_spin_ns(5 * KTD_NS_PER_MS);
        lock_give();
    }
    return NULL;
}

static void *mid_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("mid_compute", PRIO_MID);
    for (int i = 0; i < ITERATIONS; i++) {
        ktd_sleep_until_ns(g_start_ns + i * ITER_PERIOD_NS + 2 * KTD_NS_PER_MS);
        ktd_mark("work_begin");
        ktd_spin_ns(30 * KTD_NS_PER_MS);
        ktd_mark("work_end");
    }
    return NULL;
}

static void *high_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("high_control", PRIO_HIGH);
    for (int i = 0; i < ITERATIONS; i++) {
        ktd_sleep_until_ns(g_start_ns + i * ITER_PERIOD_NS + 1 * KTD_NS_PER_MS);
        lock_take();
        ktd_spin_ns(200 * KTD_NS_PER_US);
        lock_give();
    }
    return NULL;
}

int main(void)
{
    pthread_t low, mid, high;

    ktd_main_begin();
    lock_init();
    ktd_trace_start();
    ktd_mark("scenario|name=priority_inversion|variant=%s",
#ifdef KTD_FIXED
             "fixed"
#else
             "bug"
#endif
    );

    g_start_ns = ktd_now_ns() + 10 * KTD_NS_PER_MS;
    low = ktd_spawn(low_thread, NULL, PRIO_LOW);
    mid = ktd_spawn(mid_thread, NULL, PRIO_MID);
    high = ktd_spawn(high_thread, NULL, PRIO_HIGH);

    pthread_join(high, NULL);
    pthread_join(mid, NULL);
    pthread_join(low, NULL);

    ktd_trace_stop();
    printf("priority_inversion done\n");
    return EXIT_SUCCESS;
}
