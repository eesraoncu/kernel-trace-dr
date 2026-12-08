/*
 * Bug Zoo: IPC blocking chain (QNX message passing).
 *
 *   client (prio 20) --MsgSend--> server_a (config service) --MsgSend--> server_b (storage)
 *
 * The client needs an answer within 2 ms (budget_us=2000).
 *
 * BUG   (default): server_a forwards every request to server_b synchronously and
 *       server_b does 12 ms of slow work before replying. The client stays
 *       REPLY-blocked for the whole chain and blows its budget on every request.
 * FIXED (-DKTD_FIXED): server_a answers from a cached value right away and asks
 *       server_b to refresh the cache with a pulse (MsgSendPulse, no reply needed).
 *       The slow work moves off the client's critical path.
 */
#include "../common/ktd_common.h"
#include <sys/dispatch.h>

#define CLIENT_PRIO 20
#define SERVER_PRIO 15
#define BACKGROUND_PRIO 10 /* fixed variant: cache refresh runs below the client */
#define REQUESTS 20
#define REQUEST_PERIOD_NS (10 * KTD_NS_PER_MS)
#define BUDGET_US 2000
#define SLOW_WORK_NS (12 * KTD_NS_PER_MS)

#define PULSE_REFRESH (_PULSE_CODE_MINAVAIL + 1)

typedef struct {
    int req;
} ktd_msg_t;

static int g_chid_a;
static int g_chid_b;
static int g_cached_value;

static void *server_b_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("server_b_storage", SERVER_PRIO);

    for (;;) {
        union {
            ktd_msg_t msg;
            struct _pulse pulse;
        } in;
        int rcvid = MsgReceive(g_chid_b, &in, sizeof in, NULL);
        if (rcvid == -1) {
            perror("server_b MsgReceive");
            continue;
        }
        if (rcvid == 0) {
            /* Pulse from server_a: refresh the cache in the background. */
            int req = in.pulse.value.sival_int;
            ktd_mark("ipc_work_begin|req=%d|server=B", req);
            ktd_spin_ns(SLOW_WORK_NS);
            g_cached_value = req;
            ktd_mark("ipc_work_end|req=%d|server=B", req);
            continue;
        }
        ktd_mark("ipc_hop|req=%d|server=B", in.msg.req);
        ktd_mark("ipc_work_begin|req=%d|server=B", in.msg.req);
        ktd_spin_ns(SLOW_WORK_NS);
        ktd_mark("ipc_work_end|req=%d|server=B", in.msg.req);
        int value = in.msg.req;
        MsgReply(rcvid, EOK, &value, sizeof value);
    }
    return NULL;
}

static void *server_a_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("server_a_config", SERVER_PRIO);

    int coid_b = ConnectAttach(0, 0, g_chid_b, _NTO_SIDE_CHANNEL, 0);
    if (coid_b == -1) {
        perror("server_a ConnectAttach");
        return NULL;
    }

    for (;;) {
        ktd_msg_t msg;
        int rcvid = MsgReceive(g_chid_a, &msg, sizeof msg, NULL);
        if (rcvid <= 0) {
            continue;
        }
        ktd_mark("ipc_hop|req=%d|server=A", msg.req);
        int value;
#ifdef KTD_FIXED
        value = g_cached_value;
        MsgSendPulse(coid_b, BACKGROUND_PRIO, PULSE_REFRESH, msg.req);
#else
        MsgSend(coid_b, &msg, sizeof msg, &value, sizeof value);
#endif
        MsgReply(rcvid, EOK, &value, sizeof value);
    }
    return NULL;
}

static void *client_thread(void *arg)
{
    (void)arg;
    ktd_thread_begin("client_ui", CLIENT_PRIO);

    int coid_a = ConnectAttach(0, 0, g_chid_a, _NTO_SIDE_CHANNEL, 0);
    if (coid_a == -1) {
        perror("client ConnectAttach");
        return NULL;
    }

    int64_t start = ktd_now_ns() + 5 * KTD_NS_PER_MS;
    for (int req = 0; req < REQUESTS; req++) {
        ktd_sleep_until_ns(start + req * REQUEST_PERIOD_NS);
        ktd_msg_t msg = {.req = req};
        int value = 0;
        ktd_mark("ipc_begin|req=%d|budget_us=%d", req, BUDGET_US);
        MsgSend(coid_a, &msg, sizeof msg, &value, sizeof value);
        ktd_mark("ipc_end|req=%d", req);
    }
    return NULL;
}

int main(void)
{
    pthread_t client;

    ktd_main_begin();
    g_chid_a = ChannelCreate(0);
    g_chid_b = ChannelCreate(0);
    if (g_chid_a == -1 || g_chid_b == -1) {
        perror("ChannelCreate");
        return EXIT_FAILURE;
    }

    ktd_trace_start();
    ktd_mark("scenario|name=ipc_chain|variant=%s",
#ifdef KTD_FIXED
             "fixed"
#else
             "bug"
#endif
    );

    ktd_spawn(server_b_thread, NULL, SERVER_PRIO);
    ktd_spawn(server_a_thread, NULL, SERVER_PRIO);
    client = ktd_spawn(client_thread, NULL, CLIENT_PRIO);

    pthread_join(client, NULL);
    /* Give a pending background refresh (fixed variant) time to finish. */
    ktd_sleep_until_ns(ktd_now_ns() + 20 * KTD_NS_PER_MS);

    ktd_trace_stop();
    printf("ipc_chain done\n");
    return EXIT_SUCCESS; /* exiting the process ends the server threads */
}
