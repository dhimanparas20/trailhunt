/**
 * Routes. Every screen has an address (THEME.md 3); list view state (filters,
 * search, sort, page) lives in the query string inside each page.
 */

import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import { Shell } from "./components/layout";
import { Spinner } from "./components/ui";

import { Landing } from "./pages/Landing";
import { Browse } from "./pages/Browse";
import { TrekPreview } from "./pages/TrekPreview";
import { Login } from "./pages/Login";
import { Register } from "./pages/Register";
import { JoinLanding } from "./pages/JoinLanding";
import { Dashboard } from "./pages/Dashboard";
import { Profile } from "./pages/Profile";
import { HostProfile } from "./pages/HostProfile";
import { NotFound } from "./pages/NotFound";

import { TrekWorkspace, TrekOverview } from "./pages/workspace/TrekWorkspace";
import { ItineraryPage } from "./pages/workspace/ItineraryPage";
import { ChecklistPage } from "./pages/workspace/ChecklistPage";
import { MembersPage } from "./pages/workspace/MembersPage";
import { QaPage } from "./pages/workspace/QaPage";
import { ChatPage } from "./pages/workspace/ChatPage";
import { PollsPage } from "./pages/workspace/PollsPage";
import { ExpensesPage } from "./pages/workspace/ExpensesPage";

import { MyRequests } from "./pages/MyRequests";

import { OrganizeList } from "./pages/organize/OrganizeList";
import { TrekForm } from "./pages/organize/TrekForm";
import { ManageTrek } from "./pages/organize/ManageTrek";

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-muted">
        <Spinner />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" state={{ next: location.pathname }} replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Shell><Landing /></Shell>} />
      <Route path="/treks" element={<Shell><Browse /></Shell>} />
      <Route path="/treks/:slug" element={<Shell><TrekPreview /></Shell>} />
      <Route path="/host/:userId" element={<Shell><HostProfile /></Shell>} />
      <Route path="/login" element={<Shell><Login /></Shell>} />
      <Route path="/register" element={<Shell><Register /></Shell>} />
      <Route path="/join/:code" element={<Shell><JoinLanding /></Shell>} />

      <Route path="/dashboard" element={<RequireAuth><Shell><Dashboard /></Shell></RequireAuth>} />
      <Route path="/requests" element={<RequireAuth><Shell><MyRequests /></Shell></RequireAuth>} />
      <Route path="/profile" element={<RequireAuth><Shell><Profile /></Shell></RequireAuth>} />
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

      <Route path="*" element={<Shell><NotFound /></Shell>} />
    </Routes>
  );
}
