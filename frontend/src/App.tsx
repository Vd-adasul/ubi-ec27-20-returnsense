import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { Shell } from "./components/Shell";
import { LoginPage } from "./pages/LoginPage";
import { DashboardPage } from "./pages/DashboardPage";
import { SellersPage } from "./pages/SellersPage";
import { ChatPage } from "./pages/ChatPage";
import { NoticesPage } from "./pages/NoticesPage";
import { ProductsPage } from "./pages/ProductsPage";
import { TopicsPage } from "./pages/TopicsPage";
import { SellerPortalPage } from "./pages/SellerPortalPage";

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, authReady } = useAuth();
  if (!authReady) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: "var(--canvas)",
          color: "var(--ink-muted)",
          fontSize: "var(--text-sm)",
        }}
      >
        Verifying session…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <Shell />
              </RequireAuth>
            }
          >
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="sellers" element={<SellersPage />} />
            <Route path="sellers/:sellerId" element={<SellersPage />} />
            <Route path="chat" element={<ChatPage />} />
            <Route path="notices" element={<NoticesPage />} />
            <Route path="notices/:noticeId" element={<NoticesPage />} />
            <Route path="products" element={<ProductsPage />} />
            <Route path="topics" element={<TopicsPage />} />
            <Route path="seller-portal" element={<SellerPortalPage />} />
            <Route path="seller-portal/:sellerId" element={<SellerPortalPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
