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


class DwordMarkerTest(unittest.TestCase):
    """Real QNX 8.0 trace line: USREVENT printed without STR, text only in d0..dN."""

    LINE = ('t:0x4772aae0fd CPU:00 USREVENT        :EVENT:100         , d0:0x7c44544b d1:0x6c637963 '
            'd2:0x6e655f65 d3:0x616e7c64 d4:0x633d656d d5:0x72746e6f d6:0x6c5f6c6f d7:0x7c706f6f '
            'd8:0x3d716573 d9:0x69707c30 d10:0x30313d64 d11:0x38393238 d12:0x747c3136 d13:0x323d6469')

    def test_decode_dwords(self):
        from parser.markers import decode_dwords
        self.assertEqual(decode_dwords(self.LINE),
                         "KTD|cycle_end|name=control_loop|seq=0|pid=10829861|tid=2")

    def test_marker_extracted_without_str(self):
        from parser import extract_markers, parse_text
        header = "TRACEPRINTER version 1.02\n -- KERNEL EVENTS -- \n"
        trace = parse_text(header + self.LINE + "\n")
        markers = extract_markers(trace)
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0].kind, "cycle_end")
        self.assertEqual(markers[0].attrs["seq"], "0")
        self.assertEqual(markers[0].tid, 2)
