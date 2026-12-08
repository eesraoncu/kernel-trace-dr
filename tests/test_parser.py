import unittest

from parser import extract_markers, parse_text


class ParserTests(unittest.TestCase):
    def test_classic_layout_with_continuation_lines(self):
        text = (
            "  TRACE_CYCLES_PER_SEC:: 2000000000\n"
            "t:0x00000000 CPU:00 CONTROL :TIME msb:0x00000000 lsb(offset):0x00000000\n"
            "t:0x000007d0 CPU:01 PROCESS :PROCCREATE_NAME\n"
            "                      ppid:0\n"
            "                       pid:42\n"
            "                      name:proc/boot/demo\n"
            "t:0x00000fa0 CPU:01 THREAD  :THRUNNING  pid:42 tid:3 priority:20\n"
        )
        trace = parse_text(text)
        self.assertEqual(trace.header["TRACE_CYCLES_PER_SEC"], "2000000000")
        self.assertEqual(len(trace.events), 3)
        proc = trace.events[1]
        self.assertEqual((proc.cls, proc.name), ("PROCESS", "PROCCREATE_NAME"))
        self.assertEqual(proc.fields["name"], "proc/boot/demo")
        self.assertEqual(proc.ts_ns, 1000)  # 2000 cycles at 2 GHz
        run = trace.events[2]
        self.assertEqual(run.int_field("pid"), 42)
        self.assertEqual(run.int_field("priority"), 20)
        self.assertEqual(run.cpu, 1)

    def test_msb_from_control_time_event(self):
        text = (
            "  TRACE_CYCLES_PER_SEC:: 1000000000\n"
            "t:0xfffffff0 CPU:00 THREAD  :THRUNNING pid:1 tid:1\n"
            "t:0x00000000 CPU:00 CONTROL :TIME msb:0x00000001 lsb(offset):0x00000000\n"
            "t:0x00000010 CPU:00 THREAD  :THREADY pid:1 tid:1\n"
        )
        trace = parse_text(text)
        self.assertEqual([e.ts_ns for e in trace.events], [0, 16, 32])

    def test_wrap_without_control_event(self):
        text = (
            "t:0xfffffff0 CPU:00 THREAD  :THRUNNING pid:1 tid:1\n"
            "t:0x00000010 CPU:00 THREAD  :THREADY pid:1 tid:1\n"
        )
        trace = parse_text(text)
        self.assertEqual(trace.events[1].ts_ns, 32)

    def test_numbered_layout(self):
        text = (
            "e:0000000010 t:0.000.016us c:0x004be9a514 CPU:01 SYSTEM :TICK\n"
            "e:0000000011 t:0.001.016us c:0x004be9a90c CPU:01 THREAD :THREADY pid:7 tid:2\n"
        )
        trace = parse_text(text)
        self.assertEqual([e.index for e in trace.events], [10, 11])
        self.assertEqual(trace.events[1].int_field("tid"), 2)

    def test_markers(self):
        text = (
            't:0x00000064 CPU:00 USREVENT:EVENT:100, str:"KTD|lock_wait|res=A|pid=9|tid=4"\n'
            "t:0x000000c8 CPU:00 USREVENT:EVENT:100 KTD|cycle_start|name=loop|seq=3|pid=9|tid=5\n"
        )
        markers = extract_markers(parse_text(text))
        self.assertEqual([m.kind for m in markers], ["lock_wait", "cycle_start"])
        self.assertEqual(markers[0].thread_key, (9, 4))
        self.assertEqual(markers[0].attrs, {"res": "A"})
        self.assertEqual(markers[1].int_attr("seq"), 3)


if __name__ == "__main__":
    unittest.main()
