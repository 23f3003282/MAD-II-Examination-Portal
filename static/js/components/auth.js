const HOME = { admin: "/admin", examiner: "/examiner", student: "/student" };

const LoginPage = {
  data: () => ({ email: "", password: "", error: "", busy: false }),
  methods: {
    async submit() {
      this.error = ""; this.busy = true;
      try {
        const r = await api("/api/auth/login", { method: "POST", body: { email: this.email, password: this.password } });
        setSession(r.token, r.user);
        toast(`Welcome, ${r.user.name}`);
        this.$router.push(HOME[r.user.role]);
      } catch (e) { this.error = e.message; }
      this.busy = false;
    },
    fill(email, pw) { this.email = email; this.password = pw; },
  },
  template: `
  <div class="auth-wrap">
    <div class="card auth-card shadow-sm">
      <div class="card-body p-4">
        <div class="text-center mb-4">
          <div class="brand-circle mb-2"><i class="bi bi-mortarboard-fill"></i></div>
          <h4 class="mb-0">Examination Management Portal</h4>
          <small class="text-muted">Viva &amp; oral examination scheduling — V2</small>
        </div>
        <div class="alert alert-danger py-2" v-if="error">{{ error }}</div>
        <form @submit.prevent="submit">
          <div class="mb-3"><label class="form-label">Email</label>
            <input class="form-control" type="email" v-model="email" required autofocus></div>
          <div class="mb-3"><label class="form-label">Password</label>
            <input class="form-control" type="password" v-model="password" required></div>
          <button class="btn btn-primary w-100" :disabled="busy">
            <span v-if="busy" class="spinner-border spinner-border-sm"></span> Log in</button>
        </form>
        <p class="text-center mt-3 mb-2 small">New student? <router-link to="/register">Create an account</router-link></p>
        <div class="demo-box small">
          <div class="fw-semibold mb-1">Demo accounts (click to fill)</div>
          <a href="#" @click.prevent="fill('admin@emp.com','admin123')">Admin</a> ·
          <a href="#" @click.prevent="fill('meera@emp.com','examiner123')">Examiner</a> ·
          <a href="#" @click.prevent="fill('sanjoli@emp.com','student123')">Student</a>
        </div>
      </div>
    </div>
  </div>`,
};

const RegisterPage = {
  data: () => ({ f: { name: "", email: "", roll_no: "", password: "" }, error: "", busy: false }),
  methods: {
    async submit() {
      this.error = ""; this.busy = true;
      try {
        const r = await api("/api/auth/register", { method: "POST", body: this.f });
        toast(r.message);
        this.$router.push("/login");
      } catch (e) { this.error = e.message; }
      this.busy = false;
    },
  },
  template: `
  <div class="auth-wrap">
    <div class="card auth-card shadow-sm">
      <div class="card-body p-4">
        <h4 class="mb-1">Student registration</h4>
        <p class="text-muted small">Examiners are added by the admin.</p>
        <div class="alert alert-danger py-2" v-if="error">{{ error }}</div>
        <form @submit.prevent="submit">
          <div class="mb-2"><label class="form-label">Full name</label><input class="form-control" v-model="f.name" required></div>
          <div class="mb-2"><label class="form-label">Roll number</label><input class="form-control" v-model="f.roll_no" required placeholder="23f1000123"></div>
          <div class="mb-2"><label class="form-label">Email</label><input class="form-control" type="email" v-model="f.email" required></div>
          <div class="mb-3"><label class="form-label">Password</label><input class="form-control" type="password" v-model="f.password" minlength="6" required></div>
          <button class="btn btn-primary w-100" :disabled="busy">Register</button>
        </form>
        <p class="text-center mt-3 mb-0 small">Already registered? <router-link to="/login">Log in</router-link></p>
      </div>
    </div>
  </div>`,
};
