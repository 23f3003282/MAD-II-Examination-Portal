const StudentDashboard = {
  components: { StatCard, EmptyState, ExportsPanel },
  data: () => ({ s: null }),
  async mounted() { this.s = await api("/api/student/summary"); },
  template: `
  <div v-if="s">
    <h3 class="page-title">Hi, {{ $root.user.name.split(' ')[0] }} 👋</h3>
    <div class="row g-3 mb-4">
      <div class="col-6 col-lg"><stat-card icon="door-open" label="Available examinations" :value="s.available_exams" color="success"></stat-card></div>
      <div class="col-6 col-lg"><stat-card icon="clock" label="Available slots" :value="s.available_slots" color="info"></stat-card></div>
      <div class="col-6 col-lg"><stat-card icon="calendar-event" label="Upcoming examinations" :value="s.upcoming.length"></stat-card></div>
      <div class="col-6 col-lg"><stat-card icon="calendar-check" label="Booked slots" :value="s.booked" color="secondary"></stat-card></div>
      <div class="col-6 col-lg"><stat-card icon="award" label="Published results" :value="s.results" color="warning"></stat-card></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-7">
        <div class="card mb-3"><div class="card-header d-flex justify-content-between"><span><i class="bi bi-calendar-event"></i> Upcoming examinations</span>
          <router-link to="/student/bookings" class="small">All bookings →</router-link></div>
          <ul class="list-group list-group-flush" v-if="s.upcoming.length">
            <li class="list-group-item d-flex justify-content-between align-items-center" v-for="b in s.upcoming" :key="b.id">
              <div><div class="fw-semibold">{{ b.title }} <span class="badge text-bg-light border">{{ b.course_code }}</span></div>
                <small class="text-muted">{{ fmt.day(b.start_time) }}, {{ fmt.time(b.start_time) }} – {{ fmt.time(b.end_time) }} · {{ b.examiner_name }}</small></div>
              <a v-if="b.meeting_link" :href="b.meeting_link" target="_blank" class="btn btn-sm btn-outline-primary"><i class="bi bi-camera-video"></i> Join</a></li>
          </ul>
          <empty-state v-else icon="calendar" text="No upcoming examinations"></empty-state>
        </div>
        <div class="card"><div class="card-header d-flex justify-content-between"><span><i class="bi bi-door-open"></i> Open for booking</span>
          <router-link to="/student/exams" class="small">Browse all →</router-link></div>
          <ul class="list-group list-group-flush" v-if="s.open_exams.length">
            <li class="list-group-item d-flex justify-content-between align-items-center" v-for="e in s.open_exams" :key="e.id">
              <div><div class="fw-semibold">{{ e.title }} <span class="badge text-bg-light border">{{ e.course_code }}</span></div>
                <small class="text-muted">Book by {{ fmt.dt(e.booking_end) }}</small></div>
              <span v-if="e.booked" class="badge text-bg-success">Booked</span>
              <router-link v-else class="btn btn-sm btn-primary" :to="'/student/exams/' + e.id">Book slot</router-link></li>
          </ul>
          <empty-state v-else icon="door-closed" text="No examination is open for booking right now"></empty-state>
        </div>
      </div>
      <div class="col-lg-5"><exports-panel></exports-panel></div>
    </div>
  </div>`,
};

const StudentExams = {
  components: { PhaseBadge, EmptyState },
  data: () => ({ exams: [], courses: [], q: "", course_id: "", exam_type: "", phase: "" }),
  methods: {
    async load() {
      const p = new URLSearchParams({ q: this.q, course_id: this.course_id, exam_type: this.exam_type, phase: this.phase });
      const r = await api("/api/student/exams?" + p);
      this.exams = r.exams; this.courses = r.courses;
    },
    reset() { this.q = this.course_id = this.exam_type = this.phase = ""; this.load(); },
  },
  mounted() { this.load(); },
  template: `
  <div>
    <h3 class="page-title">Browse examinations</h3>
    <div class="card mb-3"><div class="card-body row g-2">
      <div class="col-md-4"><input class="form-control" placeholder="Search title or course" v-model="q" @input="load"></div>
      <div class="col-md-3"><select class="form-select" v-model="course_id" @change="load"><option value="">All courses</option>
        <option v-for="c in courses" :value="c.id" :key="c.id">{{ c.code }} – {{ c.name }}</option></select></div>
      <div class="col-md-2"><select class="form-select" v-model="exam_type" @change="load"><option value="">Any type</option>
        <option v-for="t in EXAM_TYPES" :key="t">{{ t }}</option></select></div>
      <div class="col-md-2"><select class="form-select" v-model="phase" @change="load"><option value="">Any status</option>
        <option>Slot Creation</option><option>Booking Open</option><option>Closed</option><option>Completed</option><option>Results published</option></select></div>
      <div class="col-md-1"><button class="btn btn-outline-secondary w-100" @click="reset" title="Clear filters"><i class="bi bi-x-lg"></i></button></div>
    </div></div>
    <div class="row g-3" v-if="exams.length">
      <div class="col-md-6 col-xl-4" v-for="e in exams" :key="e.id">
        <div class="card exam-card h-100"><div class="card-body">
          <div class="d-flex justify-content-between mb-1"><span class="badge text-bg-light border">{{ e.course_code }}</span><phase-badge :phase="e.phase"></phase-badge></div>
          <h5 class="mb-1">{{ e.title }}</h5>
          <div class="small text-muted mb-2">{{ e.exam_type }} · {{ e.duration_minutes }} min · {{ e.max_marks }} marks · {{ e.description }}</div>
          <div class="small"><i class="bi bi-hourglass-split"></i> Booking: {{ fmt.dt(e.booking_start) }} → {{ fmt.dt(e.booking_end) }}</div>
          <div class="small"><i class="bi bi-calendar-range"></i> Exam: {{ fmt.dt(e.exam_start) }} → {{ fmt.dt(e.exam_end) }}</div>
          <div class="small mt-2 text-success" v-if="e.my_booking"><i class="bi bi-check-circle-fill"></i> Booked: {{ fmt.dt(e.my_booking.start_time) }} ({{ e.my_booking.status }})</div>
          <div class="small mt-2 text-muted" v-else-if="e.booking_open">{{ e.seat_count - e.booking_count }} seat(s) left</div>
        </div>
        <div class="card-footer bg-transparent"><router-link class="btn btn-sm btn-primary" :to="'/student/exams/' + e.id">
          {{ e.my_booking ? 'View booking' : (e.booking_open ? 'Book a slot' : 'View details') }}</router-link></div></div>
      </div>
    </div>
    <empty-state v-else icon="search" text="No examinations match your filters"></empty-state>
  </div>`,
};

const StudentExamSlots = {
  components: { PhaseBadge, EmptyState, StatusBadge },
  data: () => ({ e: null, busy: false }),
  computed: {
    byDay() {
      const g = {};
      for (const s of this.e.slots) (g[s.start_time.slice(0, 10)] ||= []).push(s);
      return g;
    },
    canCancel() {
      const now = fmt.local(new Date());
      const mine = this.e.slots.find(s => s.id === this.e.my_booking?.slot_id);
      return this.e.my_booking?.status === "booked" && now <= this.e.booking_end && mine && mine.start_time > now;
    },
  },
  methods: {
    async load() { this.e = await api(`/api/student/exams/${this.$route.params.id}`); },
    async book(s) {
      if (!confirm(`Book ${fmt.dt(s.start_time)} with ${s.examiner_name}?`)) return;
      this.busy = true;
      try { const r = await api(`/api/student/slots/${s.id}/book`, { method: "POST" }); toast(r.message); await this.load(); }
      catch (err) { toast(err.message, "danger"); }
      this.busy = false;
    },
    async cancel() {
      if (!confirm("Cancel your booking? The seat will be released.")) return;
      try { const r = await api(`/api/student/bookings/${this.e.my_booking.id}/cancel`, { method: "POST" }); toast(r.message, "info"); this.load(); }
      catch (err) { toast(err.message, "danger"); }
    },
  },
  mounted() { this.load(); },
  template: `
  <div v-if="e">
    <router-link to="/student/exams" class="small"><i class="bi bi-arrow-left"></i> All examinations</router-link>
    <h3 class="page-title mt-2 mb-1">{{ e.title }} <phase-badge :phase="e.phase"></phase-badge></h3>
    <p class="text-muted mb-2">{{ e.course_code }} – {{ e.course_name }} · {{ e.exam_type }} · {{ e.duration_minutes }} min · {{ e.description }}</p>
    <div class="card mb-3"><div class="card-body small">
      <div class="d-flex flex-wrap gap-4 mb-1">
        <div><i class="bi bi-hourglass-split"></i> Booking: {{ fmt.dt(e.booking_start) }} → {{ fmt.dt(e.booking_end) }} (cancel until the end)</div>
        <div><i class="bi bi-list-check"></i> Rubric: {{ e.rubric.map(r => r.criterion + ' (' + r.max_marks + ')').join(', ') }}</div></div>
      <div v-if="e.instructions"><i class="bi bi-info-circle"></i> {{ e.instructions }}</div>
    </div></div>
    <div class="alert alert-success d-flex justify-content-between align-items-center" v-if="e.my_booking">
      <span><i class="bi bi-check-circle-fill"></i> Your booking status: <b class="text-capitalize">{{ e.my_booking.status }}</b>.
        <span v-if="canCancel">To change slot, cancel first and book another (one slot per examination).</span></span>
      <button class="btn btn-sm btn-outline-danger" v-if="canCancel" @click="cancel">Cancel booking</button></div>
    <div class="alert alert-warning" v-else-if="!e.booking_open">Booking is not open for this examination right now.</div>
    <div v-if="e.slots.length">
      <div v-for="(slots, day) in byDay" :key="day" class="mb-3">
        <h6 class="text-muted">{{ fmt.day(day + 'T00:00') }}</h6>
        <div class="d-flex flex-wrap gap-2">
          <div v-for="s in slots" :key="s.id" class="slot-chip" :class="{mine: e.my_booking && e.my_booking.slot_id===s.id, full: s.available<=0 || s.is_past}">
            <div class="fw-semibold">{{ fmt.time(s.start_time) }} – {{ fmt.time(s.end_time) }}</div>
            <div class="small text-muted">{{ s.examiner_name }}</div>
            <div class="small">{{ s.available }} / {{ s.capacity }} free <status-badge :status="s.status"></status-badge></div>
            <span v-if="e.my_booking && e.my_booking.slot_id===s.id" class="badge text-bg-success mt-1">Your slot</span>
            <button v-else-if="!e.my_booking && e.booking_open && s.available>0 && !s.is_past" class="btn btn-sm btn-primary mt-1"
              :disabled="busy" @click="book(s)">Book</button>
          </div>
        </div>
      </div>
    </div>
    <empty-state v-else icon="clock" text="Examiners have not released slots yet"></empty-state>
  </div>`,
};

const StudentBookings = {
  components: { StatusBadge, EmptyState },
  data: () => ({ d: null }),
  methods: {
    async load() { this.d = await api("/api/student/bookings"); },
    async cancel(b) {
      if (!confirm(`Cancel your ${b.title} booking?`)) return;
      try { const r = await api(`/api/student/bookings/${b.id}/cancel`, { method: "POST" }); toast(r.message, "info"); this.load(); }
      catch (e) { toast(e.message, "danger"); }
    },
  },
  mounted() { this.load(); },
  template: `
  <div v-if="d">
    <h3 class="page-title">My bookings</h3>
    <div class="card mb-4"><div class="card-header"><i class="bi bi-calendar-event"></i> Upcoming</div>
      <div class="table-responsive"><table class="table align-middle mb-0" v-if="d.upcoming.length">
        <thead><tr><th>Examination</th><th>Slot</th><th>Examiner</th><th>Status</th><th></th></tr></thead>
        <tbody><tr v-for="b in d.upcoming" :key="b.id">
          <td>{{ b.title }} <span class="badge text-bg-light border">{{ b.course_code }}</span></td>
          <td>{{ fmt.dt(b.start_time) }} – {{ fmt.time(b.end_time) }}
            <a v-if="b.meeting_link" :href="b.meeting_link" target="_blank" class="ms-1"><i class="bi bi-camera-video"></i></a>
            <small class="text-info d-block" v-if="b.note">{{ b.note }}</small></td>
          <td>{{ b.examiner_name }}</td><td><status-badge :status="b.status"></status-badge></td>
          <td class="text-end"><button class="btn btn-sm btn-outline-danger" v-if="b.can_cancel" @click="cancel(b)">Cancel</button>
            <small v-else class="text-muted">Deadline passed</small></td></tr></tbody></table>
        <empty-state v-else text="No upcoming bookings"></empty-state></div></div>
    <div class="card"><div class="card-header"><i class="bi bi-clock-history"></i> Examination history</div>
      <div class="table-responsive"><table class="table align-middle mb-0" v-if="d.history.length">
        <thead><tr><th>Examination</th><th>Slot</th><th>Examiner</th><th>Booking</th><th>Exam status</th><th>Result</th></tr></thead>
        <tbody><tr v-for="b in d.history" :key="b.id">
          <td>{{ b.title }} <span class="badge text-bg-light border">{{ b.course_code }}</span></td>
          <td>{{ fmt.dt(b.start_time) }}</td><td>{{ b.examiner_name }}</td><td><status-badge :status="b.status"></status-badge></td>
          <td class="small">{{ b.exam_status }}</td>
          <td><router-link v-if="b.result_published && b.status==='completed'" to="/student/results">View</router-link>
            <small v-else class="text-muted">{{ b.status === 'cancelled' ? '-' : 'Not published' }}</small></td></tr></tbody></table>
        <empty-state v-else text="No past bookings"></empty-state></div></div>
  </div>`,
};

const StudentResults = {
  components: { EmptyState },
  data: () => ({ d: null }),
  async mounted() { this.d = await api("/api/student/results"); },
  methods: { print() { window.print(); } },
  template: `
  <div v-if="d">
    <div class="d-flex justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">My results</h3>
      <button class="btn btn-outline-primary d-print-none" @click="print" v-if="d.results.length"><i class="bi bi-printer"></i> Download scorecard</button>
    </div>
    <div class="alert alert-danger" v-for="a in d.absent" :key="a.title">Marked absent in {{ a.title }} ({{ a.course_code }}).</div>
    <div class="row g-3" v-if="d.results.length">
      <div class="col-lg-6" v-for="r in d.results" :key="r.evaluation_id">
        <div class="card h-100"><div class="card-body">
          <div class="d-flex justify-content-between align-items-start">
            <div><h5 class="mb-0">{{ r.title }}</h5><small class="text-muted">{{ r.course_code }} · {{ r.examiner_name }} · {{ fmt.dt(r.start_time) }}</small></div>
            <div class="text-end"><div class="fs-3 fw-bold text-primary lh-1">{{ r.total_marks }}<small class="fs-6 text-muted">/{{ r.max_marks }}</small></div>
              <small class="text-muted">{{ r.percentage }}%</small></div>
          </div>
          <div class="mt-3" v-for="b in r.breakdown" :key="b.criterion">
            <div class="d-flex justify-content-between small"><span>{{ b.criterion }}</span><span>{{ b.marks }} / {{ b.max_marks }}</span></div>
            <div class="progress" style="height:6px"><div class="progress-bar" :style="{width: 100*b.marks/b.max_marks + '%'}"></div></div>
          </div>
          <div class="mt-3 small bg-light rounded p-2" v-if="r.remarks"><i class="bi bi-chat-quote"></i> <b>Examiner feedback:</b> {{ r.remarks }}</div>
        </div></div>
      </div>
    </div>
    <empty-state v-else icon="award" text="No published results yet"></empty-state>
  </div>`,
};
