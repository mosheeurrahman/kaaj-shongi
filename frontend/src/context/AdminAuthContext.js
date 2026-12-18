import { createContext, useContext } from "react";

export const AdminAuthContext = createContext(null);

export function useAdminAuth() {
  const auth = useContext(AdminAuthContext);
  if (!auth) throw new Error("useAdminAuth requires AdminAuthProvider");
  return auth;
}
