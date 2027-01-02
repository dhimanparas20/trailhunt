/**
 * Routes. Every screen has an address (THEME.md 3); list view state (filters,
 * search, sort, page) lives in the query string inside each page.
 */

import { useEffect } from "react";
import { Navigate, Route, Routes, useLocation, useNavigationType } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import { InstallPrompt } from "./components/InstallPrompt";
import { Shell } from "./components/layout";
import { Spinner } from "./components/ui";
import { NeedsConnection, OfflineSync } from "./components/Offline";
import { PageBoundary } from "./components/PageBoundary";
import { lazyNamed } from "./lib/lazy";
import { VisitCounter } from "./lib/visits";

// Each page is its own chunk.
const Landing = lazyNamed(() => import("./pages/Landing"), "Landing");
const Browse = lazyNamed(() => import("./pages/Browse"), "Browse");
const TrekPreview = lazyNamed(() => import("./pages/TrekPreview"), "TrekPreview");
const Login = lazyNamed(() => import("./pages/Login"), "Login");
const Register = lazyNamed(() => import("./pages/Register"), "Register");
const ForgotPassword = lazyNamed(() => import("./pages/ForgotPassword"), "ForgotPassword");
const VerifyEmail = lazyNamed(() => import("./pages/VerifyEmail"), "VerifyEmail");
const JoinLanding = lazyNamed(() => import("./pages/JoinLanding"), "JoinLanding");
const Dashboard = lazyNamed(() => import("./pages/Dashboard"), "Dashboard");
const Profile = lazyNamed(() => import("./pages/Profile"), "Profile");
const HostProfile = lazyNamed(() => import("./pages/HostProfile"), "HostProfile");
const PersonProfile = lazyNamed(() => import("./pages/PersonProfile"), "PersonProfile");
const Connections = lazyNamed(() => import("./pages/Connections"), "Connections");
const ConnectionChat = lazyNamed(() => import("./pages/ConnectionChat"), "ConnectionChat");
const Uptime = lazyNamed(() => import("./pages/Uptime"), "Uptime");
const NotFound = lazyNamed(() => import("./pages/NotFound"), "NotFound");
const TrekWorkspace = lazyNamed(() => import("./pages/workspace/TrekWorkspace"), "TrekWorkspace");
const TrekOverview = lazyNamed(() => import("./pages/workspace/TrekWorkspace"), "TrekOverview");
const ItineraryPage = lazyNamed(() => import("./pages/workspace/ItineraryPage"), "ItineraryPage");
const ChecklistPage = lazyNamed(() => import("./pages/workspace/ChecklistPage"), "ChecklistPage");
const MembersPage = lazyNamed(() => import("./pages/workspace/MembersPage"), "MembersPage");
const QaPage = lazyNamed(() => import("./pages/workspace/QaPage"), "QaPage");
const ChatPage = lazyNamed(() => import("./pages/workspace/ChatPage"), "ChatPage");
const PollsPage = lazyNamed(() => import("./pages/workspace/PollsPage"), "PollsPage");
const ExpensesPage = lazyNamed(() => import("./pages/workspace/ExpensesPage"), "ExpensesPage");
const OrganizeList = lazyNamed(() => import("./pages/organize/OrganizeList"), "OrganizeList");
const TrekForm = lazyNamed(() => import("./pages/organize/TrekForm"), "TrekForm");
const ManageTrek = lazyNamed(() => import("./pages/organize/ManageTrek"), "ManageTrek");
const AdminApp = lazyNamed(() => import("./admin/AdminApp"), "AdminApp");

/** The pages that work from the saved copy. */
const OFFLINE_PAGES = /^\/trek\/[^/]+(\/(checklist|itinerary))?\/?$/;

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, ready, offlineSession } = useAuth();
  const location = useLocation();
  if (!ready) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-muted">
        <Spinner />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" state={{ next: location.pathname + location.search }} replace />;
  }
  if (offlineSession && !OFFLINE_PAGES.test(location.pathname)) {
    return <Shell><NeedsConnection /></Shell>;
  }
  return <>{children}</>;
}

/** A new page starts at its top; Back and Forward keep the browser's position. */
function ScrollToTop() {
  const { pathname } = useLocation();
  const type = useNavigationType();
  useEffect(() => {
    if (type !== "POP") window.scrollTo(0, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);
  return null;
}

export function App() {
  return (
    <PageBoundary resetKey="app">
      <OfflineSync />
      <ScrollToTop />
      <VisitCounter />
      <InstallPrompt />
      <Routes>
        <Route path="/" element={<Shell bleed><Landing /></Shell>} />
        <Route path="/treks" element={<Shell><Browse /></Shell>} />
        <Route path="/treks/:slug" element={<Shell><TrekPreview /></Shell>} />
        <Route path="/host/:userId" element={<Shell><HostProfile /></Shell>} />
        <Route path="/uptime" element={<Shell><Uptime /></Shell>} />
        <Route path="/login" element={<Shell><Login /></Shell>} />
        <Route path="/register" element={<Shell><Register /></Shell>} />
        <Route path="/join/:code" element={<Shell><JoinLanding /></Shell>} />
        <Route path="/forgot-password" element={<Shell><ForgotPassword /></Shell>} />
        <Route path="/verify-email" element={<RequireAuth><Shell><VerifyEmail /></Shell></RequireAuth>} />

        <Route path="/dashboard" element={<RequireAuth><Shell><Dashboard /></Shell></RequireAuth>} />
        <Route path="/requests" element={<Navigate to="/dashboard?view=requests" replace />} />
        <Route path="/profile" element={<RequireAuth><Shell><Profile /></Shell></RequireAuth>} />
        <Route path="/people/:userId" element={<RequireAuth><Shell><PersonProfile /></Shell></RequireAuth>} />
        <Route path="/connections" element={<RequireAuth><Shell><Connections /></Shell></RequireAuth>} />
        <Route path="/connections/chat/:userId" element={<RequireAuth><Shell focus><ConnectionChat /></Shell></RequireAuth>} />
        <Route path="/organize" element={<RequireAuth><Shell><OrganizeList /></Shell></RequireAuth>} />
        <Route path="/organize/new" element={<RequireAuth><Shell><TrekForm /></Shell></RequireAuth>} />
        <Route path="/organize/:slug/edit" element={<RequireAuth><Shell><TrekForm /></Shell></RequireAuth>} />
        <Route path="/organize/:slug" element={<RequireAuth><Shell><ManageTrek /></Shell></RequireAuth>} />

        {/* Member workspace */}
        <Route path="/trek/:slug" element={<RequireAuth><TrekWorkspace /></RequireAuth>}>
          <Route index element={<TrekOverview />} />
          <Route path="itinerary" element={<ItineraryPage />} />
          <Route path="checklist" element={<ChecklistPage />} />
          <Route path="members" element={<MembersPage />} />
          <Route path="qa" element={<QaPage />} />
          <Route path="chat" element={<ChatPage />} />
          <Route path="polls" element={<PollsPage />} />
          <Route path="expenses" element={<ExpensesPage />} />
        </Route>

        <Route path="/admin/*" element={<AdminApp />} />
        <Route path="*" element={<Shell><NotFound /></Shell>} />
      </Routes>
    </PageBoundary>
  );
}
