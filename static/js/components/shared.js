// Small reusable components used by every role.

const NavBar = {
  computed: {
    user: () => store.user,
    links() {
      const r = store.user?.role;
      if (r === "admin") return [
        ["/admin", "speedometer2", "Dashboard"], ["/admin/exams", "journal-text", "Examinations"],
        ["/admin/courses", "book", "Courses"], ["/admin/users", "people", "Users"],
        ["/admin/slots", "clock", "All slots"], ["/admin/bookings", "calendar-check", "Bookings"]];
      if (r === "examiner") return [
        ["/examiner", "speedometer2", "Dashboard"], ["/examiner/exams", "journal-text", "My examinations"]];
      if (r === "student") return [
        ["/student", "speedometer2", "Dashboard"], ["/student/exams", "search", "Browse exams"],
        ["/student/bookings", "calendar-check", "My bookings"], ["/student/results", "award", "Results"]];
      return [];
    },
  },
  methods: {
    logout() { setSession(null, null); toast("Logged out"); this.$router.push("/login"); },
  },
  template: `
  <nav class="navbar navbar-expand-lg navbar-dark emp-nav mb-4" v-if="user">
    <div class="container">
      <router-link class="navbar-brand fw-semibold" :to="links[0][0]">
        <i class="bi bi-mortarboard-fill me-1"></i> EMP <span class="badge text-bg-light ms-1">V2</span>
      </router-link>
      <button class="navbar-toggler" data-bs-toggle="collapse" data-bs-target="#nav"><span class="navbar-toggler-icon"></span></button>
      <div class="collapse navbar-collapse" id="nav">
        <ul class="navbar-nav me-auto">
          <li class="nav-item" v-for="l in links" :key="l[0]">
            <router-link class="nav-link" :to="l[0]" exact-active-class="active">
              <i :class="'bi bi-' + l[1]"></i> {{ l[2] }}
            </router-link>
          </li>
        </ul>
        <router-link to="/profile" class="navbar-text me-3 small text-decoration-none text-white" title="Edit profile">
          <i class="bi bi-person-circle"></i> {{ user.name }}
          <span class="badge rounded-pill text-bg-warning text-capitalize ms-1">{{ user.role }}</span>
        </router-link>
        <button class="btn btn-sm btn-outline-light" @click="logout"><i class="bi bi-box-arrow-right"></i> Logout</button>
      </div>
    </div>
  </nav>`,
};

const Toasts = {
  computed: { toasts: () => store.toasts },
  template: `
  <div class="toast-container position-fixed bottom-0 end-0 p-3" style="z-index:2000">
    <div v-for="t in toasts" :key="t.id" class="toast show align-items-center border-0" :class="'text-bg-' + t.type">
      <div class="d-flex"><div class="toast-body">{{ t.message }}</div></div>
    </div>
  </div>`,
};

const StatCard = {
  props: ["icon", "label", "value", "color"],
  template: `
  <div class="card stat-card h-100">
    <div class="card-body d-flex align-items-center gap-3">
      <div class="stat-icon" :class="'bg-' + (color || 'primary') + '-subtle text-' + (color || 'primary')">
        <i :class="'bi bi-' + icon"></i>
      </div>
      <div><div class="fs-4 fw-bold lh-1">{{ value ?? '–' }}</div><div class="text-muted small">{{ label }}</div></div>
    </div>
  </div>`,
};

const PhaseBadge = {
  props: ["phase"],
  computed: {
    cls() {
      return { "Draft": "secondary", "Slot Creation": "info", "Booking Open": "success", "Closed": "warning",
               "Completed": "dark", "Results published": "primary" }[this.phase] || "secondary";
    },
  },
  template: `<span class="badge" :class="'text-bg-' + cls">{{ phase }}</span>`,
};

const StatusBadge = {
  props: ["status"],
  computed: {
    cls() {
      return { booked: "primary", completed: "success", cancelled: "secondary", absent: "danger",
               Available: "success", Full: "warning", Cancelled: "secondary", Completed: "dark" }[this.status] || "light";
    },
  },
  template: `<span class="badge text-capitalize" :class="'text-bg-' + cls">{{ status }}</span>`,
};

// A simple Vue-controlled modal (no Bootstrap JS state to keep in sync).
const Modal = {
  props: ["title", "size"],
  emits: ["close"],
  template: `
  <div class="modal d-block emp-backdrop" tabindex="-1" @click.self="$emit('close')">
    <div class="modal-dialog modal-dialog-scrollable" :class="size ? 'modal-' + size : ''">
      <div class="modal-content">
        <div class="modal-header"><h5 class="modal-title">{{ title }}</h5>
          <button type="button" class="btn-close" @click="$emit('close')"></button></div>
        <div class="modal-body"><slot></slot></div>
        <div class="modal-footer" v-if="$slots.footer"><slot name="footer"></slot></div>
      </div>
    </div>
  </div>`,
};

// Async CSV export (Celery job) with polling until the file is ready.
const ExportsPanel = {
  data: () => ({ jobs: [], timer: null, busy: false }),
  computed: {
    label() { return store.user?.role === "student" ? "Export my examination history" : "Export bookings & marks"; },
  },
  methods: {
    async load() {
      const before = new Set(this.jobs.filter(j => j.status === "pending").map(j => j.id));
      this.jobs = await api("/api/exports");
      // alert once a background job we were waiting for has finished
      this.jobs.filter(j => before.has(j.id) && j.status === "done")
        .forEach(j => toast(`CSV ready: ${j.file_name}`, "success"));
      if (this.jobs.some(j => j.status === "pending")) this.timer = setTimeout(this.load, 2000);
    },
    async start() {
      this.busy = true;
      try {
        const r = await api("/api/exports", { method: "POST" });
        toast(r.message, "info");
        this.jobs.unshift({ id: r.id, status: "pending", created_at: fmt.local(new Date()) });
        clearTimeout(this.timer); this.timer = setTimeout(this.load, 800);
      }
      catch (e) { toast(e.message, "danger"); }
      this.busy = false;
    },
    download(j) { downloadFile(`/api/exports/${j.id}/download`, j.file_name); },
  },
  mounted() { this.load(); },
  unmounted() { clearTimeout(this.timer); },
  template: `
  <div class="card">
    <div class="card-header d-flex justify-content-between align-items-center">
      <span><i class="bi bi-filetype-csv"></i> CSV export <small class="text-muted">(runs as a background job)</small></span>
      <button class="btn btn-sm btn-outline-primary" @click="start" :disabled="busy"><i class="bi bi-download"></i> {{ label }}</button>
    </div>
    <ul class="list-group list-group-flush" v-if="jobs.length">
      <li class="list-group-item d-flex justify-content-between align-items-center small" v-for="j in jobs.slice(0,4)" :key="j.id">
        <span>Job #{{ j.id }} · {{ fmt.dt(j.created_at) }}</span>
        <span v-if="j.status === 'done'"><button class="btn btn-sm btn-link p-0" @click="download(j)">{{ j.file_name }}</button></span>
        <span v-else class="badge" :class="j.status === 'failed' ? 'text-bg-danger' : 'text-bg-warning'">{{ j.status }}</span>
      </li>
    </ul>
  </div>`,
};

const EmptyState = {
  props: ["icon", "text"],
  template: `<div class="text-center text-muted py-5"><i :class="'bi bi-' + (icon || 'inbox') + ' fs-1 d-block mb-2'"></i>{{ text }}</div>`,
};

const ProfilePage = {
  data: () => ({ f: null, busy: false }),
  async mounted() {
    const u = (await api("/api/auth/me")).user;
    this.f = { ...u, current_password: "", new_password: "" };
  },
  methods: {
    async save() {
      this.busy = true;
      try {
        const r = await api("/api/auth/profile", { method: "PUT", body: this.f });
        setSession(store.token, r.user);
        toast(r.message);
        this.f.current_password = this.f.new_password = "";
      } catch (e) { toast(e.message, "danger"); }
      this.busy = false;
    },
  },
  template: `
  <div class="row justify-content-center" v-if="f"><div class="col-lg-6">
    <h3 class="page-title">My profile</h3>
    <div class="card"><div class="card-body">
      <form @submit.prevent="save">
        <div class="mb-2"><label class="form-label">Email</label><input class="form-control" :value="f.email" disabled></div>
        <div class="mb-2"><label class="form-label">Full name</label><input class="form-control" v-model="f.name" required></div>
        <div class="mb-2"><label class="form-label">Phone</label><input class="form-control" v-model="f.phone" pattern="[0-9+ -]{0,15}"></div>
        <div class="mb-2" v-if="f.role==='student'"><label class="form-label">Roll number</label><input class="form-control" v-model="f.roll_no" required></div>
        <div class="mb-2" v-if="f.role==='examiner'"><label class="form-label">Department</label><input class="form-control" v-model="f.department"></div>
        <hr><h6>Change password <small class="text-muted">(optional)</small></h6>
        <div class="row g-2 mb-3">
          <div class="col"><input class="form-control" type="password" placeholder="Current password" v-model="f.current_password" :required="!!f.new_password"></div>
          <div class="col"><input class="form-control" type="password" placeholder="New password" v-model="f.new_password" minlength="6"></div>
        </div>
        <button class="btn btn-primary" :disabled="busy">Save profile</button>
      </form>
    </div></div>
  </div></div>`,
};
