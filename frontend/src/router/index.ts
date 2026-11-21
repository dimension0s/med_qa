import type { App } from "vue";
import { createRouter, createWebHashHistory, type RouteRecordRaw } from "vue-router";

export const Layout = () => import("@/layouts/index.vue");

export const constantRoutes: RouteRecordRaw[] = [
  {
    path: "/login",
    component: () => import("@/views/login/index.vue"),
    meta: { hidden: true },
  },
  {
    path: "/",
    component: Layout,
    redirect: "/user-chat",
    children: [
      // ================= 用户端 =================
      {
        path: "user-chat",
        name: "UserChat",
        component: () => import("@/views/Chat.vue"),
        // 修复图标黑方块：改为 Element Plus 标准图标名
        meta: { title: "用户问答", icon: "ChatLineRound" },
      },
      // ================= 管理端 =================
      {
        path: "/admin",
        name: "Admin",
        redirect: "/admin/documents",
        meta: { title: "开发者后台", icon: "Setting" },
        children: [
          {
            path: "documents",
            name: "AdminDocuments",
            component: () => import("@/views/admin/Documents.vue"),
            meta: { title: "文件管理", icon: "Document" },
          },
          {
            path: "documents/:fileId/images",
            name: "AdminDocumentImages",
            component: () => import("@/views/admin/Images.vue"),
            meta: { title: "图片标注", hidden: true },
          },
          {
            path: "config",
            name: "AdminConfig",
            component: () => import("@/views/admin/Config.vue"),
            // 修复图标黑方块
            meta: { title: "全局配置", icon: "Tools" },
          },
        ],
      },
    ],
  },
  {
    path: "/:pathMatch(.*)*",
    redirect: "/user-chat",
  },
];

const router = createRouter({
  history: createWebHashHistory(),
  routes: constantRoutes,
  scrollBehavior: () => ({ left: 0, top: 0 }),
});

export function setupRouter(app: App<Element>) {
  app.use(router);
}

export default router;
