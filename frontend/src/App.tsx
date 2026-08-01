import { AdminPage } from "./pages/AdminPage";
import { StudioPage } from "./pages/StudioPage";

export default function App() {
  return window.location.pathname.startsWith("/admin") ? <AdminPage /> : <StudioPage />;
}
