import { Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { DiscoveryLocationContext, useDiscoveryState } from "../hooks/useDiscoveryLocation.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";

function CustomerPortal({ customerId }) {
  const { pathname } = useLocation();
  const { profileRevision } = useAuth();
  const discovery = useDiscoveryState(customerId, /^\/customer\/(home|search|assistant)\/?$/i.test(pathname), profileRevision);
  return <DiscoveryLocationContext value={discovery}><Outlet /></DiscoveryLocationContext>;
}

export default function RoleRoute({ role }) {
  const { account } = useAuth();
  if (account?.role !== role) return <NotFoundPage />;
  return role === "customer" ? <CustomerPortal key={account.id} customerId={account.id} /> : <Outlet />;
}
