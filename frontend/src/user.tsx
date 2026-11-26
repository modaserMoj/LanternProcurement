import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { api, getUserId, setUserId } from "./api";

type User = { id: number; name: string; role: string; title: string; email: string; expertise_areas: string[] };
type Ctx = { user: User | null; users: User[]; switchTo: (id: number) => void; isAdmin: boolean };

const UserCtx = createContext<Ctx>({ user: null, users: [], switchTo: () => {}, isAdmin: false });

export function UserProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { data: users = [] } = useQuery<User[]>({ queryKey: ["users"], queryFn: () => api("/users") });
  const [uid, setUid] = useState<number | null>(getUserId());

  useEffect(() => {
    if (users.length && (!uid || !users.find((u) => u.id === uid))) {
      const admin = users.find((u) => u.role === "admin") || users[0];
      setUserId(admin.id);
      setUid(admin.id);
    }
  }, [users, uid]);

  const switchTo = (id: number) => {
    setUserId(id);
    setUid(id);
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "users" && q.queryKey[0] !== "meta" && q.queryKey[0] !== "health" });
  };
  const user = users.find((u) => u.id === uid) || null;
  return <UserCtx.Provider value={{ user, users, switchTo, isAdmin: user?.role === "admin" }}>{children}</UserCtx.Provider>;
}

export const useUser = () => useContext(UserCtx);
