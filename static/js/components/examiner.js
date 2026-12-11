const ExaminerDashboard = {
  components: { StatCard, ExportsPanel, StatusBadge, EmptyState },
  data: () => ({ s: null, exams: [] }),
  async mounted() {
    [this.s, this.exams] = await Promise.all([api("/api/examiner/summary"), api("/api/examiner/exams")]);
  },
  template: `
  <div v-if="s">
    <h3 class="page-title">Examiner dashboard</h3>
    <div class="row g-3 mb-4">
      <div class="col-6 col-lg-3"><stat-card icon="journal-text" label="Assigned examinations" :value="s.exams"></stat-card></div>
      <div class="col-6 col-lg-3"><stat-card icon="clock" label="Created slots" :value="s.slots" color="info"></stat-card></div>
      <div class="col-6 col-lg-3"><stat-card icon="people" label="Booked students" :value="s.booked_students" color="success"></stat-card></div>
      <div class="col-6 col-lg-3"><stat-card icon="pencil-square" label="Pending evaluations" :value="s.pending" color="warning"></stat-card></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-7">
        <div class="card mb-3"><div class="card-header"><i class="bi bi-journal-text"></i> Assigned examinations</div>
          <ul class="list-group list-group-flush">
            <li class="list-group-item d-flex justify-content-between align-items-center" v-for="e in exams" :key="e.id">
              <div><router-link :to="'/examiner/exams/' + e.id" class="fw-semibold">{{ e.title }}</router-link>
                <small class="text-muted d-block">{{ e.course_code }} · {{ e.booking_count }} booked · {{ e.evaluated_count }} evaluated</small></div>
              <span class="badge" :class="e.slot_creation_open ? 'text-bg-info' : 'text-bg-light border'">{{ e.slot_creation_open ? 'Create slots now' : e.phase }}</span>
            </li></ul></div>
        <div class="card"><div class="card-header"><i class="bi bi-calendar-day"></i> Today's schedule</div>
          <ul class="list-group list-group-flush" v-if="s.today.length">
            <li class="list-group-item d-flex justify-content-between align-items-center" v-for="t in s.today" :key="t.booking_id">
              <div><div class="fw-semibold">{{ fmt.time(t.start_time) }} – {{ fmt.time(t.end_time) }} · {{ t.student_name }}</div>
                <small class="text-muted">{{ t.title }}</small></div>
              <div><status-badge :status="t.status"></status-badge>
                <router-link class="btn btn-sm btn-outline-primary ms-2" :to="'/examiner/evaluate/' + t.booking_id">Evaluate</router-link></div>
            </li></ul>
          <empty-state v-else icon="cup-hot" text="No examinations scheduled today"></empty-state></div>
      </div>
      <div class="col-lg-5"><exports-panel></exports-panel></div>
    </div>
  </div>`,
};

const ExaminerExams = {
  components: { PhaseBadge, EmptyState },
  data: () => ({ exams: null }),
  async mounted() { this.exams = await api("/api/examiner/exams"); },
  template: `
  <div>
    <h3 class="page-title">My examinations</h3>
    <div class="row g-3" v-if="exams && exams.length">
      <div class="col-md-6 col-xl-4" v-for="e in exams" :key="e.id">
        <div class="card exam-card h-100"><div class="card-body">
          <div class="d-flex justify-content-between mb-1"><span class="badge text-bg-light border">{{ e.course_code }}</span><phase-badge :phase="e.phase"></phase-badge></div>
          <h5 class="mb-1">{{ e.title }}</h5>
          <div class="small text-muted mb-2">{{ e.exam_type }} · {{ e.duration_minutes }} min · {{ e.max_marks }} marks</div>
          <div class="small"><i class="bi bi-pencil-square"></i> Slot creation: {{ fmt.dt(e.slot_creation_start) }} → {{ fmt.dt(e.slot_creation_end) }}</div>
          <div class="small"><i class="bi bi-calendar-range"></i> Exam: {{ fmt.dt(e.exam_start) }} → {{ fmt.dt(e.exam_end) }}</div>
          <div class="small text-muted mt-2">{{ e.booking_count }} booked · {{ e.evaluated_count }} evaluated
            <span v-if="e.i_completed" class="text-success ms-1"><i class="bi bi-check-circle-fill"></i> you marked completed</span></div>
        </div>
        <div class="card-footer bg-transparent"><router-link class="btn btn-sm btn-primary" :to="'/examiner/exams/' + e.id">Slots &amp; students</router-link></div></div>
      </div>
    </div>
    <empty-state v-else-if="exams" text="No examinations assigned to you yet"></empty-state>
  </div>`,
};

const ExaminerExamDetail = {
  components: { PhaseBadge, StatusBadge, EmptyState, Modal },
  data: () => ({ e: null, f: null, bulk: true, edit: null }),
  computed: {
    preview() { // how many slots the bulk form will create
      if (!this.f || !this.bulk || !this.f.duration) return 1;
      const span = (new Date(this.f.end_time) - new Date(this.f.start_time)) / 60000;
      const d = +this.f.duration, g = +this.f.gap || 0;
      return span >= d ? Math.floor((span + g) / (d + g)) : 0;
    },
    pending() { return this.e.slots.reduce((n, s) => n + s.bookings.filter(b => b.status === "booked").length, 0); },
  },
  methods: {
    async load() {
      this.e = await api(`/api/examiner/exams/${this.$route.params.id}`);
      if (!this.f) {
        const start = new Date(Math.max(new Date(this.e.exam_start), Date.now()));
        start.setMinutes(0, 0, 0); start.setHours(start.getHours() + 1);
        const end = new Date(start); end.setHours(end.getHours() + 1);
        this.f = { start_time: fmt.local(start), end_time: fmt.local(end), duration: this.e.duration_minutes,
                   gap: 5, capacity: 1, meeting_link: "" };
      }
    },
    async create() {
      const body = { ...this.f };
      if (!this.bulk) { delete body.duration; delete body.gap; }
      try { const r = await api(`/api/examiner/exams/${this.e.id}/slots`, { method: "POST", body }); toast(r.message); this.load(); }
      catch (err) { toast(err.message, "danger"); }
    },
    async saveEdit() {
      try { const r = await api(`/api/examiner/slots/${this.edit.id}`, { method: "PUT", body: this.edit }); toast(r.message); this.edit = null; this.load(); }
      catch (err) { toast(err.message, "danger"); }
    },
    async del(s) {
      if (!confirm("Remove this slot?")) return;
      try { await api(`/api/examiner/slots/${s.id}`, { method: "DELETE" }); toast("Slot removed"); this.load(); }
      catch (err) { toast(err.message, "danger"); }
    },
    async complete() {
      if (!confirm("Mark this examination as completed for your slots?")) return;
      try { const r = await api(`/api/examiner/exams/${this.e.id}/complete`, { method: "POST" }); toast(r.message); this.load(); }
      catch (err) { toast(err.message, "danger"); }
    },
    started(s) { return new Date(s.start_time) <= new Date(); },
  },
  mounted() { this.load(); },
  template: `
  <div v-if="e">
    <router-link to="/examiner/exams" class="small"><i class="bi bi-arrow-left"></i> My examinations</router-link>
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mt-2">
      <div><h3 class="page-title mb-1">{{ e.title }} <phase-badge :phase="e.phase"></phase-badge></h3>
        <p class="text-muted mb-2">Exam window {{ fmt.dt(e.exam_start) }} → {{ fmt.dt(e.exam_end) }} · {{ e.duration_minutes }} min per student</p></div>
      <div>
        <span v-if="e.i_completed" class="badge text-bg-success p-2"><i class="bi bi-check-circle"></i> You marked this completed</span>
        <button v-else class="btn btn-outline-success" @click="complete" :disabled="pending > 0"
          :title="pending ? pending + ' student(s) still to evaluate' : ''"><i class="bi bi-flag"></i> Mark examination completed</button>
      </div>
    </div>
    <div class="card mb-3"><div class="card-body small">
      <span class="fw-semibold">Rubric ({{ e.max_marks }} marks):</span>
      <span v-for="r in e.rubric" :key="r.id" class="badge text-bg-light border me-1">{{ r.criterion }} · {{ r.max_marks }}</span>
    </div></div>
    <div class="row g-3">
      <div class="col-lg-4">
        <div class="card"><div class="card-header"><i class="bi bi-plus-circle"></i> Create slots</div>
          <div class="card-body" v-if="e.slot_creation_open">
            <form @submit.prevent="create">
              <div class="form-check form-switch mb-2"><input class="form-check-input" type="checkbox" id="bulk" v-model="bulk">
                <label class="form-check-label" for="bulk">Split a time range into many slots</label></div>
              <div class="mb-2"><label class="form-label small">{{ bulk ? 'From' : 'Start' }}</label>
                <input type="datetime-local" class="form-control" v-model="f.start_time" :min="e.exam_start" :max="e.exam_end" required></div>
              <div class="mb-2"><label class="form-label small">{{ bulk ? 'To' : 'End' }}</label>
                <input type="datetime-local" class="form-control" v-model="f.end_time" :min="e.exam_start" :max="e.exam_end" required></div>
              <div class="row g-2 mb-2" v-if="bulk">
                <div class="col"><label class="form-label small">Minutes per slot</label><input type="number" min="5" class="form-control" v-model="f.duration" required></div>
                <div class="col"><label class="form-label small">Break (min)</label><input type="number" min="0" class="form-control" v-model="f.gap"></div>
              </div>
              <div class="row g-2 mb-3">
                <div class="col-4"><label class="form-label small">Capacity</label><input type="number" min="1" class="form-control" v-model="f.capacity" required></div>
                <div class="col-8"><label class="form-label small">Meeting link (optional)</label><input type="url" class="form-control" v-model="f.meeting_link" placeholder="https://meet.google.com/…"></div>
              </div>
              <button class="btn btn-primary w-100" :disabled="!preview">Create {{ preview }} slot{{ preview === 1 ? '' : 's' }}</button>
            </form>
          </div>
          <div class="card-body text-muted small" v-else>
            Slot creation is closed (status <b>{{ e.status }}</b>; period {{ fmt.dt(e.slot_creation_start) }} → {{ fmt.dt(e.slot_creation_end) }}).
            The admin opens it by setting the status to "Slot Creation".</div>
        </div>
      </div>
      <div class="col-lg-8">
        <div class="card"><div class="card-header"><i class="bi bi-clock"></i> My slots</div>
          <ul class="list-group list-group-flush" v-if="e.slots.length">
            <li class="list-group-item" v-for="s in e.slots" :key="s.id">
              <div class="d-flex justify-content-between align-items-center">
                <div><span class="fw-semibold">{{ fmt.day(s.start_time) }}, {{ fmt.time(s.start_time) }} – {{ fmt.time(s.end_time) }}</span>
                  <status-badge :status="s.status" class="ms-2"></status-badge>
                  <small class="text-muted ms-2">{{ s.booked }}/{{ s.capacity }} booked</small>
                  <a v-if="s.meeting_link" :href="s.meeting_link" target="_blank" class="small ms-2"><i class="bi bi-camera-video"></i> link</a></div>
                <div v-if="e.slots_editable && !s.booked" class="text-nowrap">
                  <button class="btn btn-sm btn-outline-secondary me-1" @click="edit={...s}"><i class="bi bi-pencil"></i></button>
                  <button class="btn btn-sm btn-outline-danger" @click="del(s)"><i class="bi bi-trash"></i></button></div>
              </div>
              <div v-for="b in s.bookings" :key="b.id" class="d-flex justify-content-between align-items-center mt-2 ps-3 border-start">
                <div>{{ b.student_name }} <small class="text-muted">{{ b.roll_no }}</small> <status-badge :status="b.status"></status-badge>
                  <small v-if="b.total_marks != null" class="ms-2">{{ b.total_marks }} / {{ b.max_marks }}</small></div>
                <router-link v-if="started(s)" class="btn btn-sm" :class="b.status==='completed' ? 'btn-outline-secondary' : 'btn-primary'"
                  :to="'/examiner/evaluate/' + b.id">{{ b.status === 'completed' ? 'View / edit marks' : 'Evaluate' }}</router-link>
                <small v-else class="text-muted">Evaluate after slot starts</small>
              </div>
            </li>
          </ul>
          <empty-state v-else icon="clock" text="No slots yet"></empty-state>
        </div>
      </div>
    </div>
    <modal v-if="edit" title="Update slot" @close="edit=null">
      <form id="slotForm" @submit.prevent="saveEdit">
        <div class="row g-2 mb-2">
          <div class="col"><label class="form-label small">Start</label><input type="datetime-local" class="form-control" v-model="edit.start_time" required></div>
          <div class="col"><label class="form-label small">End</label><input type="datetime-local" class="form-control" v-model="edit.end_time" required></div>
        </div>
        <div class="row g-2">
          <div class="col-4"><label class="form-label small">Capacity</label><input type="number" min="1" class="form-control" v-model="edit.capacity" required></div>
          <div class="col-8"><label class="form-label small">Meeting link</label><input type="url" class="form-control" v-model="edit.meeting_link"></div>
        </div>
      </form>
      <template #footer><button class="btn btn-primary" form="slotForm">Save</button></template>
    </modal>
  </div>`,
};

const EvaluatePage = {
  data: () => ({ b: null, scores: {}, remarks: "", busy: false }),
  computed: {
    total() { return Object.values(this.scores).reduce((s, v) => s + (+v || 0), 0); },
    locked() { return this.b?.exam.result_published; },
  },
  methods: {
    async load() {
      this.b = await api(`/api/examiner/bookings/${this.$route.params.id}`);
      const ev = this.b.evaluation;
      this.scores = Object.fromEntries(this.b.exam.rubric.map(r => [r.id, ev ? ev.scores[r.id] : ""]));
      this.remarks = ev ? ev.remarks : "";
    },
    async save() {
      this.busy = true;
      try {
        const r = await api(`/api/examiner/bookings/${this.b.id}/evaluate`, { method: "POST", body: { scores: this.scores, remarks: this.remarks } });
        toast(r.message); this.$router.push("/examiner/exams/" + this.b.exam_id);
      } catch (e) { toast(e.message, "danger"); }
      this.busy = false;
    },
    async absent() {
      if (!confirm("Mark this student absent?")) return;
      try { const r = await api(`/api/examiner/bookings/${this.b.id}/absent`, { method: "POST" }); toast(r.message, "info"); this.$router.back(); }
      catch (e) { toast(e.message, "danger"); }
    },
  },
  mounted() { this.load(); },
  template: `
  <div v-if="b" class="row justify-content-center"><div class="col-lg-8">
    <a href="#" class="small" @click.prevent="$router.back()"><i class="bi bi-arrow-left"></i> Back</a>
    <div class="card mt-2"><div class="card-body">
      <h4 class="mb-0">{{ b.student_name }}</h4>
      <div class="text-muted small mb-3">{{ b.roll_no }} · {{ b.email }} · {{ b.exam.title }} · {{ fmt.dt(b.start_time) }}</div>
      <div class="alert alert-info py-2 small" v-if="locked">Results are published, marks are read-only.</div>
      <form @submit.prevent="save">
        <table class="table align-middle">
          <thead><tr><th>Criterion</th><th style="width:140px">Marks</th><th>Max</th><th>Weight</th></tr></thead>
          <tbody><tr v-for="r in b.exam.rubric" :key="r.id">
            <td>{{ r.criterion }}<small class="text-muted d-block" v-if="r.description">{{ r.description }}</small></td>
            <td><input type="number" class="form-control" v-model="scores[r.id]" min="0" :max="r.max_marks" step="0.5" required :disabled="locked"></td>
            <td class="text-muted">{{ r.max_marks }}</td><td class="text-muted small">{{ r.weightage }}%</td></tr></tbody>
          <tfoot><tr class="fw-bold"><td>Total</td><td>{{ total }}</td><td>{{ b.exam.max_marks }}</td><td></td></tr></tfoot>
        </table>
        <label class="form-label">Remarks / feedback for the student</label>
        <textarea class="form-control mb-3" rows="3" v-model="remarks" :disabled="locked" maxlength="1000"></textarea>
        <div class="d-flex gap-2" v-if="!locked">
          <button class="btn btn-primary" :disabled="busy"><i class="bi bi-check2"></i> Submit evaluation</button>
          <button type="button" class="btn btn-outline-danger ms-auto" v-if="b.status==='booked'" @click="absent">Mark absent</button>
        </div>
      </form>
    </div></div>
  </div></div>`,
};
