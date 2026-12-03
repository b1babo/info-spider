// 路由：与后端 /api 结构同构的真实路径； History 路由（BrowserRouter）
import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Overview } from "./views/Overview";
import { Library } from "./views/Library";
import { ResourceDetail } from "./views/ResourceDetail";
import { Stats } from "./views/Stats";
import { Actors } from "./views/Actors";
import { Sessions } from "./views/Sessions";
import { SessionDetail } from "./views/SessionDetail";
import { Profiles } from "./views/Profiles";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Overview />} />
        <Route path="/resources" element={<Library />} />
        <Route path="/resources/:pk" element={<ResourceDetail />} />
        <Route path="/stats" element={<Stats />} />
        <Route path="/actors" element={<Actors />} />
        <Route path="/actors/:name" element={<Actors />} />
        <Route path="/sessions" element={<Sessions />} />
        <Route path="/sessions/:sid" element={<SessionDetail />} />
        <Route path="/profiles" element={<Profiles />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
