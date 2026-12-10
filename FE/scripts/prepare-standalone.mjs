import { existsSync } from "node:fs";
import { cp, mkdir } from "node:fs/promises";

if (!existsSync(".next/standalone")) {
    console.log(
        "Standalone: bỏ qua sao chép vì bản build hiện tại không dùng chế độ standalone.",
    );
    process.exit(0);
}

await mkdir(".next/standalone/.next", { recursive: true });
await cp("public", ".next/standalone/public", { recursive: true });
await cp(".next/static", ".next/standalone/.next/static", { recursive: true });
console.log("Standalone: đã đóng gói public, JavaScript, CSS và font.");
