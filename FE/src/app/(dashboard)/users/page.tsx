import type { Metadata } from "next";
import { UserManagement } from "@/components/users/user-management";

export const metadata: Metadata = {
    title: "Tài khoản & phân quyền — NIDR",
};

export default function UsersPage() {
    return <UserManagement />;
}
