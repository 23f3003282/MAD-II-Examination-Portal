const EXAM_STATUSES = ["Draft", "Slot Creation", "Booking Open", "Closed", "Completed"];
const EXAM_TYPES = ["Viva", "Practical", "Project Demo", "Assessment"];

// ---------------------------------------------------------------- Chart.js wrapper
const BarChart = {
  props: ["labels", "datasets", "type"],
  mounted() {
    if (!window.Chart) return;
    this.chart = new Chart(this.$refs.c, {
      type: this.type || "bar",
      data: { labels: this.labels, datasets: this.datasets },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } },
                 scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
  },
  unmounted() { this.chart?.destroy(); },
  template: `<div style="height:240px"><canvas ref="c"></canvas></div>`,
};

// ---------------------------------------------------------------- Admin dashboard + statistics
const AdminDashboard = {
  components: { StatCard, ExportsPanel, BarChart },
  data: () => ({ s: null }),
  async mounted() { this.s = await api("/api/admin/stats"); },
  template: `
  <div v-if="s">
    <h3 class="page-title">Admin dashboard</h3>
    <div class="row g-3 mb-4">
      <div class="col-6 col-lg-2"><stat-card icon="book" label="Courses" :value="s.courses" color="secondary"></stat-card></div>
      <div class="col-6 col-lg-2"><stat-card icon="journal-text" label="Examinations" :value="s.exams" color="warning"></stat-card></div>
      <div class="col-6 col-lg-2"><stat-card icon="people" label="Students" :value="s.students"></stat-card></div>
      <div class="col-6 col-lg-2"><stat-card icon="person-badge" label="Examiners" :value="s.examiners" color="info"></stat-card></div>
      <div class="col-6 col-lg-2"><stat-card icon="clock" label="Exam slots" :value="s.slots" color="dark"></stat-card></div>
      <div class="col-6 col-lg-2"><stat-card icon="calendar-check" label="Bookings" :value="s.bookings" color="success"></stat-card></div>
    </div>
    <div class="row g-3 mb-3">
      <div class="col-lg-6"><div class="card h-100"><div class="card-header"><i class="bi bi-bar-chart"></i> Bookings vs evaluated, by examination</div>
        <div class="card-body"><bar-chart :labels="s.per_exam.map(e => e.title)" :datasets="[
          {label: 'Bookings', data: s.per_exam.map(e => e.bookings), backgroundColor: '#818cf8'},
          {label: 'Evaluated', data: s.per_exam.map(e => e.evaluated), backgroundColor: '#34d399'}]"></bar-chart></div></div></div>
      <div class="col-lg-6"><div class="card h-100"><div class="card-header"><i class="bi bi-person-workspace"></i> Examiner workload</div>
        <div class="card-body"><bar-chart :labels="s.examiner_workload.map(e => e.name)" :datasets="[
          {label: 'Slots', data: s.examiner_workload.map(e => e.slots), backgroundColor: '#60a5fa'},
          {label: 'Evaluations', data: s.examiner_workload.map(e => e.evaluations), backgroundColor: '#fbbf24'}]"></bar-chart></div></div></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-7"><div class="card h-100"><div class="card-header"><i class="bi bi-graph-up"></i> Booking trend (last 14 days)</div>
        <div class="card-body"><bar-chart type="line" :labels="s.booking_trend.map(d => d.day.slice(5))" :datasets="[
          {label: 'New bookings', data: s.booking_trend.map(d => d.n), borderColor: '#4338ca', backgroundColor: '#4338ca', tension: .3}]"></bar-chart></div></div></div>
      <div class="col-lg-5">
        <div class="card mb-3"><div class="card-header"><i class="bi bi-flag"></i> Examinations by status</div>
          <ul class="list-group list-group-flush"><li class="list-group-item d-flex justify-content-between" v-for="x in s.exams_by_status" :key="x.status">
            <span>{{ x.status }}</span><span class="badge text-bg-light border">{{ x.n }}</span></li></ul></div>
        <exports-panel></exports-panel>
      </div>
    </div>
  </div>`,
};

// ---------------------------------------------------------------- Courses
const AdminCourses = {
  components: { Modal, EmptyState },
  data: () => ({ courses: [], q: "", form: null }),
  methods: {
    async load() { this.courses = await api("/api/admin/courses?q=" + encodeURIComponent(this.q)); },
    edit(c) { this.form = c ? { ...c } : { code: "", name: "", description: "", status: "Active" }; },
    async save() {
      try {
        if (this.form.id) await api(`/api/admin/courses/${this.form.id}`, { method: "PUT", body: this.form });
        else await api("/api/admin/courses", { method: "POST", body: this.form });
        toast("Course saved"); this.form = null; this.load();
      } catch (e) { toast(e.message, "danger"); }
    },
    async remove(c) {
      if (!confirm(`Delete ${c.code}? Its ${c.exam_count} examination(s) and all bookings will also be deleted.`)) return;
      await api(`/api/admin/courses/${c.id}`, { method: "DELETE" }); toast("Course deleted"); this.load();
    },
  },
  mounted() { this.load(); },
  template: `
  <div>
    <div class="d-flex flex-wrap gap-2 justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">Courses</h3>
      <div class="d-flex gap-2">
        <input class="form-control" placeholder="Search code or name" v-model="q" @input="load">
        <button class="btn btn-primary text-nowrap" @click="edit()"><i class="bi bi-plus-lg"></i> New course</button>
      </div>
    </div>
    <div class="card"><div class="table-responsive"><table class="table table-hover align-middle mb-0" v-if="courses.length">
      <thead><tr><th>Code</th><th>Name</th><th>Description</th><th>Status</th><th>Exams</th><th></th></tr></thead>
      <tbody><tr v-for="c in courses" :key="c.id">
        <td class="fw-semibold">{{ c.code }}</td><td>{{ c.name }}</td><td class="text-muted small">{{ c.description }}</td>
        <td><span class="badge" :class="c.status==='Active' ? 'text-bg-success' : 'text-bg-secondary'">{{ c.status }}</span></td>
        <td>{{ c.exam_count }}</td>
        <td class="text-end text-nowrap">
          <button class="btn btn-sm btn-outline-secondary me-1" @click="edit(c)"><i class="bi bi-pencil"></i></button>
          <button class="btn btn-sm btn-outline-danger" @click="remove(c)"><i class="bi bi-trash"></i></button></td>
      </tr></tbody></table>
      <empty-state v-else text="No courses found"></empty-state></div>
    </div>
    <modal v-if="form" :title="form.id ? 'Edit course' : 'New course'" @close="form=null">
      <form id="courseForm" @submit.prevent="save">
        <div class="row g-2 mb-2">
          <div class="col-7"><label class="form-label">Code</label><input class="form-control" v-model="form.code" required maxlength="20"></div>
          <div class="col-5"><label class="form-label">Status</label><select class="form-select" v-model="form.status"><option>Active</option><option>Inactive</option></select></div>
        </div>
        <div class="mb-2"><label class="form-label">Name</label><input class="form-control" v-model="form.name" required></div>
        <div><label class="form-label">Description</label><textarea class="form-control" v-model="form.description"></textarea></div>
      </form>
      <template #footer><button class="btn btn-primary" form="courseForm">Save</button></template>
    </modal>
  </div>`,
};

// ---------------------------------------------------------------- Users (students + examiner profiles)
const AdminUsers = {
  components: { Modal, EmptyState },
  data: () => ({ users: [], role: "", q: "", form: null }),
  methods: {
    async load() { this.users = await api(`/api/admin/users?role=${this.role}&q=${encodeURIComponent(this.q)}`); },
    edit(u) {
      this.form = u ? { id: u.id, name: u.name, email: u.email, department: u.department, phone: u.phone, password: "" }
                    : { name: "", email: "", department: "", phone: "", password: "" };
    },
    async save() {
      try {
        if (this.form.id) await api(`/api/admin/examiners/${this.form.id}`, { method: "PUT", body: this.form });
        else await api("/api/admin/examiners", { method: "POST", body: this.form });
        toast("Examiner saved"); this.form = null; this.load();
      } catch (e) { toast(e.message, "danger"); }
    },
    async toggle(u) { const r = await api(`/api/admin/users/${u.id}/toggle`, { method: "POST" }); toast(r.message, "info"); this.load(); },
  },
  mounted() { this.load(); },
  template: `
  <div>
    <div class="d-flex flex-wrap gap-2 justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">Students &amp; examiners</h3>
      <div class="d-flex gap-2">
        <select class="form-select" v-model="role" @change="load" style="max-width:160px">
          <option value="">All roles</option><option value="student">Students</option><option value="examiner">Examiners</option></select>
        <input class="form-control" placeholder="Name, email, roll no, dept." v-model="q" @input="load">
        <button class="btn btn-primary text-nowrap" @click="edit()"><i class="bi bi-person-plus"></i> Add examiner</button>
      </div>
    </div>
    <div class="card"><div class="table-responsive"><table class="table table-hover align-middle mb-0" v-if="users.length">
      <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Role</th><th>Roll no / Dept.</th><th>Activity</th><th>Status</th><th></th></tr></thead>
      <tbody><tr v-for="u in users" :key="u.id" :class="{'table-secondary': !u.is_active}">
        <td class="fw-semibold">{{ u.name }}</td><td class="small">{{ u.email }}</td><td class="small">{{ u.phone || '-' }}</td>
        <td><span class="badge text-capitalize" :class="u.role==='examiner' ? 'text-bg-info' : 'text-bg-light border'">{{ u.role }}</span></td>
        <td class="small">{{ u.roll_no || u.department || '-' }}</td>
        <td class="small text-muted">{{ u.role === 'student' ? u.bookings + ' booking(s)' : u.exams + ' exam(s)' }}</td>
        <td><span class="badge" :class="u.is_active ? 'text-bg-success' : 'text-bg-danger'">{{ u.is_active ? 'Active' : 'Inactive' }}</span></td>
        <td class="text-end text-nowrap">
          <button v-if="u.role==='examiner'" class="btn btn-sm btn-outline-secondary me-1" @click="edit(u)"><i class="bi bi-pencil"></i></button>
          <button class="btn btn-sm" :class="u.is_active ? 'btn-outline-danger' : 'btn-outline-success'" @click="toggle(u)">
            {{ u.is_active ? 'Deactivate' : 'Activate' }}</button></td>
      </tr></tbody></table>
      <empty-state v-else text="No users match"></empty-state></div>
    </div>
    <modal v-if="form" :title="form.id ? 'Edit examiner' : 'Add examiner'" @close="form=null">
      <form id="exForm" @submit.prevent="save">
        <div class="mb-2"><label class="form-label">Name</label><input class="form-control" v-model="form.name" required></div>
        <div class="mb-2"><label class="form-label">Email</label><input class="form-control" type="email" v-model="form.email" :disabled="!!form.id" required></div>
        <div class="row g-2 mb-2">
          <div class="col"><label class="form-label">Department</label><input class="form-control" v-model="form.department"></div>
          <div class="col"><label class="form-label">Phone</label><input class="form-control" v-model="form.phone" pattern="[0-9+ -]{0,15}"></div>
        </div>
        <div><label class="form-label">{{ form.id ? 'New password (optional)' : 'Password' }}</label>
          <input class="form-control" type="password" v-model="form.password" :required="!form.id" minlength="6"></div>
      </form>
      <template #footer><button class="btn btn-primary" form="exForm">Save</button></template>
    </modal>
  </div>`,
};

// ---------------------------------------------------------------- Examination status control (open/close periods)
const StatusControl = {
  props: ["exam"],
  emits: ["changed"],
  methods: {
    async set(status) {
      try {
        const r = await api(`/api/admin/exams/${this.exam.id}/status`, { method: "POST", body: { status } });
        toast(r.message); this.$emit("changed");
      } catch (e) { toast(e.message, "danger"); }
    },
  },
  template: `
  <div class="btn-group btn-group-sm flex-wrap">
    <button v-for="s in EXAM_STATUSES" :key="s" class="btn" :class="exam.status===s ? 'btn-primary' : 'btn-outline-primary'"
      @click="exam.status!==s && set(s)" :title="'Set status: ' + s">{{ s }}</button>
  </div>`,
};

// ---------------------------------------------------------------- Examinations list + form
const blankExam = () => {
  const d = n => { const x = new Date(); x.setDate(x.getDate() + n); x.setHours(9, 0, 0, 0); return fmt.local(x); };
  return { course_id: "", title: "", exam_type: "Viva", description: "", instructions: "", duration_minutes: 15,
           slot_creation_start: d(0), slot_creation_end: d(3), booking_start: d(4), booking_end: d(7),
           exam_start: d(5), exam_end: d(12), status: "Draft",
           examiner_ids: [], rubric: [{ criterion: "Concept clarity", description: "", max_marks: 10 }] };
};

const AdminExams = {
  components: { Modal, PhaseBadge, EmptyState, StatusControl },
  data: () => ({ exams: [], courses: [], examiners: [], form: null, q: "", status: "" }),
  computed: {
    rubricTotal() { return (this.form?.rubric || []).reduce((s, r) => s + (+r.max_marks || 0), 0); },
  },
  methods: {
    async load() { this.exams = await api(`/api/admin/exams?q=${encodeURIComponent(this.q)}&status=${this.status}`); },
    async open(exam) {
      [this.courses, this.examiners] = await Promise.all([api("/api/admin/courses"), api("/api/admin/users?role=examiner")]);
      if (!exam) { this.form = blankExam(); return; }
      const e = await api(`/api/admin/exams/${exam.id}`);
      this.form = { ...e, examiner_ids: e.examiners.map(x => x.id), rubric: e.rubric.map(r => ({ ...r })) };
    },
    weight(r) { return this.rubricTotal ? (100 * (+r.max_marks || 0) / this.rubricTotal).toFixed(1) : 0; },
    async save() {
      try {
        if (this.form.id) await api(`/api/admin/exams/${this.form.id}`, { method: "PUT", body: this.form });
        else await api("/api/admin/exams", { method: "POST", body: this.form });
        toast("Examination saved"); this.form = null; this.load();
      } catch (e) { toast(e.message, "danger"); }
    },
    async remove(e) {
      if (!confirm(`Delete "${e.title}" with all its slots, bookings and marks?`)) return;
      await api(`/api/admin/exams/${e.id}`, { method: "DELETE" }); toast("Examination deleted"); this.load();
    },
  },
  mounted() { this.load(); },
  template: `
  <div>
    <div class="d-flex flex-wrap gap-2 justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">Examinations</h3>
      <div class="d-flex gap-2">
        <input class="form-control" placeholder="Search" v-model="q" @input="load">
        <select class="form-select" v-model="status" @change="load"><option value="">Any status</option>
          <option v-for="s in EXAM_STATUSES" :key="s">{{ s }}</option></select>
        <button class="btn btn-primary text-nowrap" @click="open()"><i class="bi bi-plus-lg"></i> New examination</button>
      </div>
    </div>
    <div class="row g-3" v-if="exams.length">
      <div class="col-md-6 col-xl-4" v-for="e in exams" :key="e.id">
        <div class="card exam-card h-100">
          <div class="card-body">
            <div class="d-flex justify-content-between mb-1">
              <span class="badge text-bg-light border">{{ e.course_code }}</span><phase-badge :phase="e.phase"></phase-badge></div>
            <h5 class="card-title mb-1">{{ e.title }}</h5>
            <div class="small text-muted mb-2">{{ e.exam_type }} · {{ e.duration_minutes }} min · {{ e.max_marks }} marks · {{ e.examiners.map(x=>x.name).join(', ') }}</div>
            <div class="small"><i class="bi bi-pencil-square"></i> Slot creation: {{ fmt.dt(e.slot_creation_start) }} → {{ fmt.dt(e.slot_creation_end) }}</div>
            <div class="small"><i class="bi bi-hourglass-split"></i> Booking: {{ fmt.dt(e.booking_start) }} → {{ fmt.dt(e.booking_end) }}</div>
            <div class="small"><i class="bi bi-calendar-range"></i> Exam: {{ fmt.dt(e.exam_start) }} → {{ fmt.dt(e.exam_end) }}</div>
            <div class="small mt-2 text-muted">{{ e.slot_count }} slots · {{ e.booking_count }}/{{ e.seat_count }} booked · {{ e.evaluated_count }} evaluated</div>
          </div>
          <div class="card-footer bg-transparent d-flex gap-1">
            <router-link class="btn btn-sm btn-primary" :to="'/admin/exams/' + e.id"><i class="bi bi-gear"></i> Manage</router-link>
            <button class="btn btn-sm btn-outline-secondary" @click="open(e)"><i class="bi bi-pencil"></i> Edit</button>
            <button class="btn btn-sm btn-outline-danger ms-auto" @click="remove(e)"><i class="bi bi-trash"></i></button>
          </div>
        </div>
      </div>
    </div>
    <empty-state v-else icon="journal-x" text="No examinations found"></empty-state>

    <modal v-if="form" :title="form.id ? 'Edit examination' : 'New examination'" size="xl" @close="form=null">
      <form id="examForm" @submit.prevent="save">
        <div class="row g-2">
          <div class="col-md-5"><label class="form-label">Course</label>
            <select class="form-select" v-model="form.course_id" required>
              <option value="" disabled>Choose…</option>
              <option v-for="c in courses" :value="c.id" :key="c.id">{{ c.code }} – {{ c.name }}</option></select></div>
          <div class="col-md-4"><label class="form-label">Examination name</label><input class="form-control" v-model="form.title" required></div>
          <div class="col-md-2"><label class="form-label">Type</label>
            <select class="form-select" v-model="form.exam_type"><option v-for="t in EXAM_TYPES" :key="t">{{ t }}</option></select></div>
          <div class="col-md-1"><label class="form-label">Min.</label><input type="number" min="5" max="240" class="form-control" v-model="form.duration_minutes" required title="Duration per student"></div>
          <div class="col-md-6"><label class="form-label">Description</label><input class="form-control" v-model="form.description"></div>
          <div class="col-md-6"><label class="form-label">Instructions <small class="text-muted">(sent in reminders)</small></label><input class="form-control" v-model="form.instructions"></div>
        </div>
        <h6 class="mt-3"><i class="bi bi-calendar3"></i> Timeline</h6>
        <div class="row g-2">
          <div class="col-md-4 col-lg-2"><label class="form-label small">Slot creation start</label><input type="datetime-local" class="form-control" v-model="form.slot_creation_start" required></div>
          <div class="col-md-4 col-lg-2"><label class="form-label small">Slot creation end</label><input type="datetime-local" class="form-control" v-model="form.slot_creation_end" required></div>
          <div class="col-md-4 col-lg-2"><label class="form-label small">Booking start</label><input type="datetime-local" class="form-control" v-model="form.booking_start" required></div>
          <div class="col-md-4 col-lg-2"><label class="form-label small">Booking end (cancel deadline)</label><input type="datetime-local" class="form-control" v-model="form.booking_end" required></div>
          <div class="col-md-4 col-lg-2"><label class="form-label small">Exam window start</label><input type="datetime-local" class="form-control" v-model="form.exam_start" required></div>
          <div class="col-md-4 col-lg-2"><label class="form-label small">Exam window end</label><input type="datetime-local" class="form-control" v-model="form.exam_end" required></div>
        </div>
        <div class="form-text">Status (open/close slot creation and booking) is changed from the Manage page.</div>
        <h6 class="mt-3"><i class="bi bi-person-badge"></i> Assigned examiners</h6>
        <div class="d-flex flex-wrap gap-3">
          <div class="form-check" v-for="x in examiners" :key="x.id">
            <input class="form-check-input" type="checkbox" :id="'x'+x.id" :value="x.id" v-model="form.examiner_ids">
            <label class="form-check-label" :for="'x'+x.id">{{ x.name }} <small class="text-muted">{{ x.department }}</small></label></div>
        </div>
        <h6 class="mt-3 d-flex justify-content-between"><span><i class="bi bi-list-check"></i> Rubric</span>
          <span class="badge text-bg-primary">Maximum marks {{ rubricTotal }}</span></h6>
        <div class="row g-2 mb-2 align-items-center" v-for="(r, i) in form.rubric" :key="i">
          <div class="col-md-4"><input class="form-control" placeholder="Criterion" v-model="r.criterion" required></div>
          <div class="col-md-4"><input class="form-control" placeholder="Description" v-model="r.description"></div>
          <div class="col-md-2"><input class="form-control" type="number" min="0.5" step="0.5" v-model="r.max_marks" required title="Max marks"></div>
          <div class="col-md-1 small text-muted">{{ weight(r) }}%</div>
          <div class="col-md-1"><button type="button" class="btn btn-outline-danger w-100" @click="form.rubric.splice(i,1)" :disabled="form.rubric.length===1"><i class="bi bi-x-lg"></i></button></div>
        </div>
        <button type="button" class="btn btn-sm btn-outline-primary" @click="form.rubric.push({criterion:'', description:'', max_marks:5})"><i class="bi bi-plus"></i> Add criterion</button>
      </form>
      <template #footer><button class="btn btn-primary" form="examForm">Save examination</button></template>
    </modal>
  </div>`,
};

// ---------------------------------------------------------------- Slot edit (reschedule / change examiner) + booking reschedule
const SlotEditModal = {
  components: { Modal },
  props: ["slotData"],
  emits: ["close", "saved"],
  data() {
    const s = this.slotData;
    return { f: { start_time: s.start_time, end_time: s.end_time, examiner_id: s.examiner_id }, examiners: [] };
  },
  async mounted() { this.examiners = await api("/api/admin/users?role=examiner"); },
  methods: {
    async save() {
      try { const r = await api(`/api/admin/slots/${this.slotData.id}`, { method: "PUT", body: this.f }); toast(r.message); this.$emit("saved"); }
      catch (e) { toast(e.message, "danger"); }
    },
  },
  template: `
  <modal title="Reschedule slot / change examiner" @close="$emit('close')">
    <form id="slotEdit" @submit.prevent="save">
      <div class="row g-2 mb-2">
        <div class="col"><label class="form-label small">Start</label><input type="datetime-local" class="form-control" v-model="f.start_time" required></div>
        <div class="col"><label class="form-label small">End</label><input type="datetime-local" class="form-control" v-model="f.end_time" required></div>
      </div>
      <label class="form-label small">Examiner</label>
      <select class="form-select" v-model="f.examiner_id"><option v-for="x in examiners" :value="x.id" :key="x.id" :disabled="!x.is_active">{{ x.name }}</option></select>
      <div class="form-text">Booked students move with the slot. Use only in exceptional situations.</div>
    </form>
    <template #footer><button class="btn btn-primary" form="slotEdit">Save</button></template>
  </modal>`,
};

const RescheduleModal = {
  components: { Modal },
  props: ["booking"],
  emits: ["close", "saved"],
  data: () => ({ slots: [], slot_id: "" }),
  async mounted() {
    this.slots = (await api(`/api/admin/slots?exam_id=${this.booking.exam_id}`))
      .filter(s => s.id !== this.booking.slot_id && s.status !== "Cancelled");
  },
  methods: {
    async save() {
      try {
        const r = await api(`/api/admin/bookings/${this.booking.id}/reschedule`, { method: "POST", body: { slot_id: this.slot_id } });
        toast(r.message); this.$emit("saved");
      } catch (e) { toast(e.message, "danger"); }
    },
  },
  template: `
  <modal :title="'Reschedule ' + booking.student_name" @close="$emit('close')">
    <p class="small text-muted">Move the student to another slot of this examination (also how you reassign them to another examiner).</p>
    <select class="form-select" v-model="slot_id" size="8">
      <option v-for="s in slots" :key="s.id" :value="s.id" :disabled="s.booked >= s.capacity">
        {{ fmt.dt(s.start_time) }} – {{ fmt.time(s.end_time) }} · {{ s.examiner_name }} · {{ s.booked }}/{{ s.capacity }}</option>
    </select>
    <template #footer><button class="btn btn-primary" :disabled="!slot_id" @click="save">Move booking</button></template>
  </modal>`,
};

// ---------------------------------------------------------------- One examination: status, slots, bookings, publish
const AdminExamDetail = {
  components: { PhaseBadge, StatusBadge, EmptyState, StatusControl, SlotEditModal, RescheduleModal },
  data: () => ({ e: null, editSlot: null, moveBooking: null }),
  methods: {
    async load() { this.e = await api(`/api/admin/exams/${this.$route.params.id}`); },
    async publish(flag, force = false) {
      try {
        const r = await api(`/api/admin/exams/${this.e.id}/publish`, { method: "POST", body: { publish: flag, force } });
        toast(r.message); this.load();
      } catch (err) {
        if (err.status === 409 && confirm(err.message)) return this.publish(flag, true);
        if (err.status !== 409) toast(err.message, "danger");
      }
    },
    async cancelSlot(s) {
      if (!confirm("Cancel this slot? Its students' bookings are released so they can book again.")) return;
      const r = await api(`/api/admin/slots/${s.id}/cancel`, { method: "POST" }); toast(r.message, "info"); this.load();
    },
    done() { this.editSlot = this.moveBooking = null; this.load(); },
  },
  mounted() { this.load(); },
  template: `
  <div v-if="e">
    <router-link to="/admin/exams" class="small"><i class="bi bi-arrow-left"></i> All examinations</router-link>
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mt-2 mb-3">
      <div><h3 class="page-title mb-1">{{ e.title }} <phase-badge :phase="e.phase"></phase-badge></h3>
        <div class="text-muted">{{ e.course_code }} – {{ e.course_name }} · {{ e.exam_type }} · {{ e.duration_minutes }} min ·
          Examiners: <span v-for="(x,i) in e.examiners" :key="x.id">{{ i ? ', ' : '' }}{{ x.name }}<i v-if="x.completed_at" class="bi bi-check-circle-fill text-success ms-1" title="Marked completed"></i></span></div></div>
      <div>
        <button v-if="!e.result_published" class="btn btn-success" @click="publish(true)"><i class="bi bi-megaphone"></i> Publish results</button>
        <button v-else class="btn btn-outline-warning" @click="publish(false)"><i class="bi bi-eye-slash"></i> Unpublish</button>
      </div>
    </div>
    <div class="card mb-3"><div class="card-body">
      <div class="small fw-semibold mb-2">Examination status <span class="text-muted fw-normal">— opens / closes examiner slot creation and student booking</span></div>
      <status-control :exam="e" @changed="load"></status-control>
    </div></div>
    <div class="row g-3 mb-3">
      <div class="col-md-4"><div class="card h-100"><div class="card-body small">
        <div class="fw-semibold mb-2"><i class="bi bi-calendar3"></i> Timeline</div>
        <div>Slot creation: {{ fmt.dt(e.slot_creation_start) }} → {{ fmt.dt(e.slot_creation_end) }}</div>
        <div>Booking: {{ fmt.dt(e.booking_start) }} → {{ fmt.dt(e.booking_end) }}</div>
        <div>Exam window: {{ fmt.dt(e.exam_start) }} → {{ fmt.dt(e.exam_end) }}</div></div></div></div>
      <div class="col-md-4"><div class="card h-100"><div class="card-body small">
        <div class="fw-semibold mb-2"><i class="bi bi-list-check"></i> Rubric ({{ e.max_marks }} marks)</div>
        <div v-for="r in e.rubric" :key="r.id" class="d-flex justify-content-between"><span>{{ r.criterion }}</span><span>{{ r.max_marks }} · {{ r.weightage }}%</span></div></div></div></div>
      <div class="col-md-4"><div class="card h-100"><div class="card-body small">
        <div class="fw-semibold mb-2"><i class="bi bi-graph-up"></i> Progress</div>
        <div>{{ e.slot_count }} slots · {{ e.seat_count }} seats</div><div>{{ e.booking_count }} booked</div>
        <div>{{ e.evaluated_count }} evaluated</div></div></div></div>
    </div>
    <div class="card"><div class="card-header"><i class="bi bi-clock"></i> Slots and bookings</div>
      <div class="table-responsive"><table class="table align-middle mb-0" v-if="e.slots.length">
        <thead><tr><th>Slot</th><th>Examiner</th><th>Status</th><th>Student</th><th>Booking</th><th>Marks</th><th></th></tr></thead>
        <tbody>
          <template v-for="s in e.slots" :key="s.id">
            <tr :class="{'text-muted': s.status==='Cancelled'}">
              <td class="text-nowrap">{{ fmt.dt(s.start_time) }} – {{ fmt.time(s.end_time) }}</td><td>{{ s.examiner_name }}</td>
              <td><status-badge :status="s.status"></status-badge> <small>{{ s.booked }}/{{ s.capacity }}</small></td>
              <td colspan="3" class="small text-muted">{{ s.bookings.length ? '' : 'Not booked' }}</td>
              <td class="text-end text-nowrap" v-if="s.status!=='Cancelled' && s.status!=='Completed'">
                <button class="btn btn-sm btn-outline-secondary me-1" @click="editSlot=s" title="Reschedule / change examiner"><i class="bi bi-arrow-left-right"></i></button>
                <button class="btn btn-sm btn-outline-danger" @click="cancelSlot(s)" title="Cancel slot"><i class="bi bi-x-circle"></i></button></td>
              <td v-else></td>
            </tr>
            <tr v-for="b in s.bookings" :key="'b'+b.id" class="table-light">
              <td colspan="3"></td>
              <td>{{ b.student_name }} <small class="text-muted">{{ b.roll_no }}</small> <small v-if="b.note" class="text-info d-block">{{ b.note }}</small></td>
              <td><status-badge :status="b.status"></status-badge></td>
              <td>{{ b.total_marks != null ? b.total_marks + ' / ' + b.max_marks : '-' }}</td>
              <td class="text-end"><button v-if="b.status==='booked'" class="btn btn-sm btn-outline-primary"
                @click="moveBooking={...b, exam_id: e.id, slot_id: s.id}">Reschedule</button></td>
            </tr>
          </template>
        </tbody></table>
        <empty-state v-else text="Examiners have not created slots yet"></empty-state></div>
    </div>
    <slot-edit-modal v-if="editSlot" :slot-data="editSlot" @close="editSlot=null" @saved="done"></slot-edit-modal>
    <reschedule-modal v-if="moveBooking" :booking="moveBooking" @close="moveBooking=null" @saved="done"></reschedule-modal>
  </div>`,
};

// ---------------------------------------------------------------- All examiner slots
const AdminSlots = {
  components: { StatusBadge, EmptyState, SlotEditModal },
  data: () => ({ slots: [], exams: [], examiners: [], f: { exam_id: "", examiner_id: "", status: "" }, editSlot: null }),
  methods: {
    async load() { this.slots = await api("/api/admin/slots?" + new URLSearchParams(this.f)); },
    async cancel(s) {
      if (!confirm("Cancel this slot and release its bookings?")) return;
      const r = await api(`/api/admin/slots/${s.id}/cancel`, { method: "POST" }); toast(r.message, "info"); this.load();
    },
  },
  async mounted() {
    [this.exams, this.examiners] = await Promise.all([api("/api/admin/exams"), api("/api/admin/users?role=examiner")]);
    this.load();
  },
  template: `
  <div>
    <div class="d-flex flex-wrap gap-2 justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">All examiner slots</h3>
      <div class="d-flex gap-2">
        <select class="form-select" v-model="f.exam_id" @change="load"><option value="">All examinations</option>
          <option v-for="e in exams" :value="e.id" :key="e.id">{{ e.title }}</option></select>
        <select class="form-select" v-model="f.examiner_id" @change="load"><option value="">All examiners</option>
          <option v-for="x in examiners" :value="x.id" :key="x.id">{{ x.name }}</option></select>
        <select class="form-select" v-model="f.status" @change="load"><option value="">Any status</option>
          <option>Available</option><option>Full</option><option>Cancelled</option><option>Completed</option></select>
      </div>
    </div>
    <div class="card"><div class="table-responsive"><table class="table table-sm table-hover align-middle mb-0" v-if="slots.length">
      <thead><tr><th>Date</th><th>Time</th><th>Examination</th><th>Examiner</th><th>Seats</th><th>Status</th><th>Link</th><th></th></tr></thead>
      <tbody><tr v-for="s in slots" :key="s.id">
        <td>{{ fmt.day(s.start_time) }}</td><td>{{ fmt.time(s.start_time) }} – {{ fmt.time(s.end_time) }}</td>
        <td>{{ s.exam_title }}</td><td>{{ s.examiner_name }}</td><td>{{ s.booked }}/{{ s.capacity }}</td>
        <td><status-badge :status="s.status"></status-badge></td>
        <td><a v-if="s.meeting_link" :href="s.meeting_link" target="_blank"><i class="bi bi-camera-video"></i></a></td>
        <td class="text-end text-nowrap" v-if="s.status==='Available' || s.status==='Full'">
          <button class="btn btn-sm btn-outline-secondary me-1" @click="editSlot=s"><i class="bi bi-arrow-left-right"></i></button>
          <button class="btn btn-sm btn-outline-danger" @click="cancel(s)"><i class="bi bi-x-circle"></i></button></td>
        <td v-else></td>
      </tr></tbody></table>
      <empty-state v-else text="No slots"></empty-state></div></div>
    <slot-edit-modal v-if="editSlot" :slot-data="editSlot" @close="editSlot=null" @saved="editSlot=null; load()"></slot-edit-modal>
  </div>`,
};

// ---------------------------------------------------------------- All bookings (search + reschedule)
const AdminBookings = {
  components: { StatusBadge, EmptyState, RescheduleModal },
  data: () => ({ list: [], exams: [], f: { exam_id: "", status: "", q: "" }, moveBooking: null }),
  methods: { async load() { this.list = await api("/api/admin/bookings?" + new URLSearchParams(this.f)); } },
  async mounted() { this.exams = await api("/api/admin/exams"); this.load(); },
  template: `
  <div>
    <div class="d-flex flex-wrap gap-2 justify-content-between align-items-center mb-3">
      <h3 class="page-title mb-0">All bookings</h3>
      <div class="d-flex gap-2">
        <input class="form-control" placeholder="Student, roll no, exam, examiner" v-model="f.q" @input="load">
        <select class="form-select" v-model="f.exam_id" @change="load"><option value="">All examinations</option>
          <option v-for="e in exams" :value="e.id" :key="e.id">{{ e.title }}</option></select>
        <select class="form-select" v-model="f.status" @change="load"><option value="">Any status</option>
          <option>booked</option><option>completed</option><option>absent</option><option>cancelled</option></select>
      </div>
    </div>
    <div class="card"><div class="table-responsive"><table class="table table-sm table-hover align-middle mb-0" v-if="list.length">
      <thead><tr><th>Slot</th><th>Exam</th><th>Student</th><th>Examiner</th><th>Status</th><th>Marks</th><th></th></tr></thead>
      <tbody><tr v-for="b in list" :key="b.id">
        <td>{{ fmt.dt(b.start_time) }}</td><td>{{ b.exam_title }}</td>
        <td>{{ b.student_name }} <small class="text-muted">{{ b.roll_no }}</small></td>
        <td>{{ b.examiner_name }}</td><td><status-badge :status="b.status"></status-badge> <small class="text-info" v-if="b.note">{{ b.note }}</small></td>
        <td>{{ b.total_marks != null ? b.total_marks + ' / ' + b.max_marks : '-' }}</td>
        <td class="text-end"><button v-if="b.status==='booked'" class="btn btn-sm btn-outline-primary" @click="moveBooking=b">Reschedule</button></td></tr></tbody></table>
      <empty-state v-else text="No bookings"></empty-state></div></div>
    <reschedule-modal v-if="moveBooking" :booking="moveBooking" @close="moveBooking=null" @saved="moveBooking=null; load()"></reschedule-modal>
  </div>`,
};
