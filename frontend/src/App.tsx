import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { CreatePage } from "./pages/Create";
import { HomePage } from "./pages/Home";
import { ImagesPage } from "./pages/Images";
import {
  CreditLibraryPage,
  KnowledgePage,
  ProductsLibraryPage,
} from "./pages/Library";
import { LoginPage, ProtectedRoute } from "./pages/Login";
import { ModelConfigPage } from "./pages/ModelConfig";
import { TaskWorkspacePage } from "./pages/TaskWorkspace";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/*"
        element={
          <ProtectedRoute>
            <Layout>
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/create" element={<CreatePage />} />
                <Route path="/task/:taskId" element={<TaskWorkspacePage />} />
                <Route path="/library/knowledge" element={<KnowledgePage />} />
                <Route path="/library/credit" element={<CreditLibraryPage />} />
                <Route path="/library/products" element={<ProductsLibraryPage />} />
                <Route path="/knowledge" element={<Navigate to="/library/knowledge" replace />} />
                <Route path="/images" element={<ImagesPage />} />
                <Route path="/admin/models" element={<ModelConfigPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Layout>
          </ProtectedRoute>
        }
      />
    </Routes>
  );
}
