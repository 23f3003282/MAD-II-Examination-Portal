// Router + root Vue app. Hash history so Flask only needs to serve "/".
const routes = [
  { path: "/", redirect: () => (store.user ? HOME[store.user.role] : "/login") },
  { path: "/login", component: LoginPage, meta: { guest: true } },
  { path: "/register", component: RegisterPage, meta: { guest: true } },

  { path: "/admin", component: AdminDashboard, meta: { role: "admin" } },
  { path: "/admin/exams", component: AdminExams, meta: { role: "admin" } },
  { path: "/admin/exams/:id", component: AdminExamDetail, meta: { role: "admin" } },
  { path: "/admin/courses", component: AdminCourses, meta: { role: "admin" } },
  { path: "/admin/users", component: AdminUsers, meta: { role: "admin" } },
  { path: "/admin/slots", component: AdminSlots, meta: { role: "admin" } },
  { path: "/admin/bookings", component: AdminBookings, meta: { role: "admin" } },
  { path: "/profile", component: ProfilePage, meta: { auth: true } },

  { path: "/examiner", component: ExaminerDashboard, meta: { role: "examiner" } },
  { path: "/examiner/exams", component: ExaminerExams, meta: { role: "examiner" } },
  { path: "/examiner/exams/:id", component: ExaminerExamDetail, meta: { role: "examiner" } },
  { path: "/examiner/evaluate/:id", component: EvaluatePage, meta: { role: "examiner" } },

  { path: "/student", component: StudentDashboard, meta: { role: "student" } },
  { path: "/student/exams", component: StudentExams, meta: { role: "student" } },
  { path: "/student/exams/:id", component: StudentExamSlots, meta: { role: "student" } },
  { path: "/student/bookings", component: StudentBookings, meta: { role: "student" } },
  { path: "/student/results", component: StudentResults, meta: { role: "student" } },

  { path: "/:pathMatch(.*)*", redirect: "/" },
];

const router = VueRouter.createRouter({ history: VueRouter.createWebHashHistory(), routes });

// Route guard: must be logged in, and the route must belong to the user's role.
router.beforeEach(to => {
  const user = store.user;
  if (to.meta.guest) return user ? HOME[user.role] : true;
  if (to.meta.auth && !user) return "/login";
  if (to.meta.role && !user) return "/login";
  if (to.meta.role && to.meta.role !== user.role) return HOME[user.role];
  return true;
});

const app = Vue.createApp({
  components: { NavBar, Toasts },
  computed: { user: () => store.user },
  template: `
    <nav-bar></nav-bar>
    <main :class="user ? 'container pb-5' : ''"><router-view :key="$route.fullPath"></router-view></main>
    <toasts></toasts>`,
});
app.config.globalProperties.fmt = fmt;
app.config.globalProperties.EXAM_STATUSES = EXAM_STATUSES;
app.config.globalProperties.EXAM_TYPES = EXAM_TYPES;
// Show unexpected API errors as a toast instead of failing silently.
app.config.errorHandler = err => toast(err.message || String(err), "danger");
window.addEventListener("unhandledrejection", e => toast(e.reason?.message || "Request failed", "danger"));
app.use(router).mount("#app");
