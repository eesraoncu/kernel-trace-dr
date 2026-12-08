/*
 * ktd_common.h - shared helpers for the Kernel Trace Doctor "Bug Zoo".
 *
 * Every Bug Zoo program:
 *   1. configures and starts kernel tracing itself (tracelogger runs in daemon mode: tracelogger -d1 -w ...),
 *   2. emits "KTD|..." user string events as ground-truth markers,
 *   3. pins its threads to CPU 0 so scheduling effects are reproducible on SMP targets.
 *
 * Marker format (parsed by parser/markers.py):
 *   KTD|<kind>|key=value|key=value|...|pid=<pid>|tid=<tid>
 */
#ifndef KTD_COMMON_H
#define KTD_COMMON_H

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/trace.h>

#define KTD_USER_EVENT_CODE 100
#define KTD_NS_PER_MS 1000000LL
#define KTD_NS_PER_US 1000LL

/* ---------- time ---------- */

static inline int64_t ktd_now_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static inline void ktd_sleep_until_ns(int64_t abs_ns)
{
    struct timespec ts;
    ts.tv_sec = abs_ns / 1000000000LL;
    ts.tv_nsec = abs_ns % 1000000000LL;
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL) == EINTR) {
    }
}

/* Burn CPU for the given time without blocking (simulates real work). */
static inline void ktd_spin_ns(int64_t duration_ns)
{
    int64_t end = ktd_now_ns() + duration_ns;
    volatile uint64_t sink = 0;
    while (ktd_now_ns() < end) {
        sink++;
    }
    (void)sink;
}

/* ---------- markers ---------- */

static inline void ktd_mark(const char *fmt, ...)
{
    char body[160];
    char line[224];
    va_list ap;

    va_start(ap, fmt);
    vsnprintf(body, sizeof body, fmt, ap);
    va_end(ap);

    /* On QNX pthread_t is the thread id inside the process. */
    snprintf(line, sizeof line, "KTD|%s|pid=%d|tid=%d", body, (int)getpid(), (int)pthread_self());
    TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, KTD_USER_EVENT_CODE, line);
}

/* ---------- tracing ---------- */

static inline void ktd_trace_start(void)
{
    TraceEvent(_NTO_TRACE_DELALLCLASSES);
    TraceEvent(_NTO_TRACE_CLRCLASSPID, _NTO_TRACE_KERCALL);
    TraceEvent(_NTO_TRACE_CLRCLASSTID, _NTO_TRACE_KERCALL);
    TraceEvent(_NTO_TRACE_CLRCLASSPID, _NTO_TRACE_THREAD);
    TraceEvent(_NTO_TRACE_CLRCLASSTID, _NTO_TRACE_THREAD);
    TraceEvent(_NTO_TRACE_ADDALLCLASSES);
    TraceEvent(_NTO_TRACE_SETALLCLASSESWIDE);
    TraceEvent(_NTO_TRACE_START);
}

static inline void ktd_trace_stop(void)
{
    TraceEvent(_NTO_TRACE_STOP);
    TraceEvent(_NTO_TRACE_FLUSHBUFFER);
}

/* ---------- threads ---------- */

static inline void ktd_pin_to_cpu0(void)
{
    if (ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)0x1) == -1) {
        perror("ThreadCtl(_NTO_TCTL_RUNMASK)");
    }
}

/* Every worker thread calls this first so the analyzer knows its name and priority. */
static inline void ktd_thread_begin(const char *name, int priority)
{
    ktd_pin_to_cpu0();
    ktd_mark("thread|name=%s|prio=%d", name, priority);
}

static inline pthread_t ktd_spawn(void *(*fn)(void *), void *arg, int priority)
{
    pthread_attr_t attr;
    struct sched_param param;
    pthread_t tid;
    int rc;

    pthread_attr_init(&attr);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    memset(&param, 0, sizeof param);
    param.sched_priority = priority;
    pthread_attr_setschedparam(&attr, &param);

    rc = pthread_create(&tid, &attr, fn, arg);
    pthread_attr_destroy(&attr);
    if (rc != EOK) {
        fprintf(stderr, "pthread_create failed: %s\n", strerror(rc));
        exit(EXIT_FAILURE);
    }
    return tid;
}

/* main() runs above every worker so it can always start/stop tracing. */
static inline void ktd_main_begin(void)
{
    struct sched_param param;
    memset(&param, 0, sizeof param);
    param.sched_priority = 50;
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &param);
    ktd_pin_to_cpu0();
}

#endif /* KTD_COMMON_H */
