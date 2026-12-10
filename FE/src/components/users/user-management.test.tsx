import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionContext } from "@/components/auth/session-gate";
import { UserManagement } from "./user-management";

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});

it("chặn hiển thị bảng quản trị khi đăng nhập bằng vai trò không phải admin", () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    render(
        <SessionContext.Provider
            value={{ username: "analyst_01", role: "analyst", expires_at: 9999 }}
        >
            <UserManagement />
        </SessionContext.Provider>,
    );
    expect(
        screen.getByText("Chỉ Quản trị viên mới quản lý tài khoản"),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
});

it("hiển thị danh sách tài khoản, bảo vệ tài khoản gốc và cho phép tạo người dùng mới", async () => {
    const user = userEvent.setup();
    const items = [
        {
            username: "admin",
            role: "admin",
            disabled: false,
            is_bootstrap: true,
            created_at: "2026-11-01T00:00:00Z",
            updated_at: "2026-11-01T00:00:00Z",
        },
    ];
    const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/users") && (!init?.method || init.method === "GET")) {
            return new Response(
                JSON.stringify({ items, total: items.length }),
                { status: 200 },
            );
        }
        if (url.endsWith("/api/users") && init?.method === "POST") {
            const body = JSON.parse(String(init.body));
            const created = {
                username: body.username,
                role: body.role,
                disabled: false,
                is_bootstrap: false,
                created_at: "2026-12-08T08:00:00Z",
                updated_at: "2026-12-08T08:00:00Z",
            };
            items.push(created);
            return new Response(JSON.stringify(created), { status: 201 });
        }
        return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetcher);

    render(
        <SessionContext.Provider
            value={{ username: "admin", role: "admin", expires_at: 9999 }}
        >
            <UserManagement />
        </SessionContext.Provider>,
    );

    await waitFor(() =>
        expect(screen.getByText("Quản lý qua BE/.env")).toBeInTheDocument(),
    );
    await user.type(screen.getByLabelText("Tên đăng nhập"), "reviewer_01");
    await user.type(
        screen.getByLabelText("Mật khẩu khởi tạo"),
        "reviewer-pass-123",
    );
    await user.selectOptions(
        screen.getByLabelText("Vai trò phân quyền"),
        "reviewer",
    );
    await user.click(screen.getByRole("button", { name: "Tạo tài khoản" }));

    await waitFor(() =>
        expect(
            screen.getByText(/Đã tạo tài khoản reviewer_01/),
        ).toBeInTheDocument(),
    );
    expect(screen.getByText("reviewer_01")).toBeInTheDocument();
});
