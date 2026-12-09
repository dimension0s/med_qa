import { defineMock } from "./base";

/* ------------------------------------------------------------------
 * 菜单 mock（内存态）
 * 移除了系统管理、代码生成，仅保留业务路由（由前端静态路由配置）
 * ------------------------------------------------------------------ */

const MENU_TREE: MenuTreeNode[] = [];

/* ---------------- 类型 ---------------- */

interface MenuTreeNode {
  id: string;
  parentId: string;
  name: string;
  type: string;
  routeName: string | null;
  routePath: string;
  component: string | null;
  /** 外链地址（E 型菜单：外部网址或站内路径） */
  externalUrl?: string | null;
  perm: string | null;
  visible: number;
  sort: number;
  icon: string;
  redirect: string | null;
  /** 页面缓存（DB 的 keep_alive，接口列表不返回，仅用于生成动态路由） */
  keepAlive: boolean | null;
  children: MenuTreeNode[];
}

interface MenuOptionNode {
  value: string;
  label: string;
  type: string;
  children?: MenuOptionNode[];
}

interface RouteMeta {
  title: string;
  icon: string;
  hidden: boolean;
  keepAlive?: boolean;
  /** 外链地址（E 型菜单透传，前端据此判断新标签页打开） */
  externalUrl?: string;
  params: null;
}

interface RouteNode {
  path: string;
  component: string;
  name?: string;
  redirect?: string;
  meta: RouteMeta;
  children?: RouteNode[];
}

/* ---------------- 工具函数 ---------------- */

/** 新增菜单的 id 游标 */
let nextMenuId = 20000;

/**
 * 按 id 查找菜单
 */
function findMenu(nodes: MenuTreeNode[], id: string): MenuTreeNode | undefined {
  for (const node of nodes) {
    if (node.id === id) return node;
    const hit = findMenu(node.children, id);
    if (hit) return hit;
  }
  return undefined;
}

/**
 * 从树中摘除菜单（连同其子菜单）
 */
function removeMenu(nodes: MenuTreeNode[], id: string): MenuTreeNode | undefined {
  const index = nodes.findIndex((item) => item.id === id);
  if (index !== -1) return nodes.splice(index, 1)[0];
  for (const node of nodes) {
    const hit = removeMenu(node.children, id);
    if (hit) return hit;
  }
  return undefined;
}

/**
 * 挂载菜单到父级下（父级不存在时作为顶级），同级按 sort 排序
 */
function insertMenu(node: MenuTreeNode): void {
  const parent = node.parentId === "0" ? undefined : findMenu(MENU_TREE, node.parentId);
  const bucket = parent ? parent.children : MENU_TREE;
  node.parentId = parent ? parent.id : "0";
  bucket.push(node);
  bucket.sort((a, b) => a.sort - b.sort);
}

/**
 * 按关键字过滤菜单树（命中节点保留祖先链，便于树形表格展示）
 */
function filterMenuTree(nodes: MenuTreeNode[], keywords: string): MenuTreeNode[] {
  const lower = keywords.toLowerCase();
  return nodes.reduce<MenuTreeNode[]>((acc, node) => {
    const children = filterMenuTree(node.children, keywords);
    if (node.name.toLowerCase().includes(lower) || children.length) {
      acc.push({ ...node, children });
    }
    return acc;
  }, []);
}

/**
 * 归一化 types 参数（支持 "C,M" 与重复键）
 */
function normalizeTypes(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String);
  return String(raw ?? "")
    .split(",")
    .filter(Boolean);
}

/**
 * 生成下拉树（按钮类型默认不参与上级菜单选择）
 */
function filterMenuOptions(nodes: MenuTreeNode[], types: string[]): MenuOptionNode[] {
  return nodes
    .filter((node) => !types.length || types.includes(node.type))
    .map((node) => ({
      value: node.id,
      label: node.name,
      type: node.type,
      ...(node.children.length ? { children: filterMenuOptions(node.children, types) } : {}),
    }));
}

/**
 * 菜单树 → 前端动态路由（仅目录与可见菜单）
 */
function buildRoutes(nodes: MenuTreeNode[]): RouteNode[] {
  return nodes
    .filter((node) => node.type !== "B" && node.visible === 1)
    .map((node) => {
      const meta: RouteMeta = {
        title: node.name,
        icon: node.icon,
        hidden: node.visible !== 1,
        ...(node.keepAlive ? { keepAlive: true } : {}),
        params: null,
      };

      // 外链（E）：不注册内部路由，前端按 externalUrl 新标签页打开
      if (node.type === "E") {
        return {
          path: node.externalUrl ?? "",
          component: "",
          meta: { ...meta, externalUrl: node.externalUrl ?? "" },
        };
      }

      // 目录（Layout 容器）：保留分组信息，递归子路由
      if (!node.component || node.component === "Layout") {
        return {
          path: node.routePath,
          component: "Layout",
          name: node.routePath,
          ...(node.redirect ? { redirect: node.redirect } : {}),
          meta,
          ...(node.children.length ? { children: buildRoutes(node.children) } : {}),
        };
      }

      // 页面：顶级由前端自动套 Layout，子级直接用相对路径
      return {
        path: node.routePath,
        component: node.component,
        name: node.routeName ?? undefined,
        meta,
        ...(node.children.length ? { children: buildRoutes(node.children) } : {}),
      };
    });
}

/* ---------------- 接口 ---------------- */

export default defineMock([
  // 当前用户的路由（由菜单树实时生成）
  {
    url: "menus/routes",
    method: ["GET"],
    body() {
      return {
        code: "00000",
        data: buildRoutes(MENU_TREE),
        msg: "一切ok",
      };
    },
  },

  // 菜单树形表格（支持关键字搜索）
  {
    url: "menus",
    method: ["GET"],
    body({ query }) {
      const keywords = String(query?.keywords ?? "").trim();
      return {
        code: "00000",
        data: keywords ? filterMenuTree(MENU_TREE, keywords) : MENU_TREE,
        msg: "一切ok",
      };
    },
  },

  // 菜单下拉列表（可按类型过滤）
  {
    url: "menus/options",
    method: ["GET"],
    body({ query }) {
      const types = normalizeTypes((query as Record<string, unknown>)?.types);
      return {
        code: "00000",
        data: filterMenuOptions(MENU_TREE, types),
        msg: "一切ok",
      };
    },
  },

  // 新增菜单（支持按权限前缀生成增删改查按钮）
  {
    url: "menus",
    method: ["POST"],
    body({ body }) {
      const node: MenuTreeNode = {
        id: String(nextMenuId++),
        parentId: String(body.parentId ?? "0"),
        name: body.name ?? "",
        type: body.type ?? "M",
        routeName: body.routeName ?? null,
        routePath: body.routePath ?? "",
        component: body.component ?? null,
        externalUrl: body.externalUrl ?? null,
        perm: body.perm ?? null,
        visible: body.visible ?? 1,
        sort: Number(body.sort ?? 1),
        icon: body.icon ?? "",
        redirect: body.redirect ?? null,
        keepAlive: body.keepAlive === 1 || body.keepAlive === true ? true : null,
        children: [],
      };

      if (body.generateCrudButtons && node.type === "M" && body.buttonPermPrefix) {
        ["查询:list", "新增:create", "修改:update", "删除:delete"].forEach(
          (pair: string, index: number) => {
            const [label, action] = pair.split(":");
            node.children.push({
              id: String(nextMenuId++),
              parentId: node.id,
              name: `${node.name}${label}`,
              type: "B",
              routeName: null,
              routePath: "",
              component: null,
              perm: `${body.buttonPermPrefix}:${action}`,
              visible: 1,
              sort: index + 1,
              icon: "",
              redirect: null,
              keepAlive: null,
              children: [],
            });
          },
        );
      }

      insertMenu(node);
      return {
        code: "00000",
        data: null,
        msg: "新增菜单" + node.name + "成功",
      };
    },
  },

  // 获取菜单表单数据
  {
    url: "menus/:id/form",
    method: ["GET"],
    body: ({ params }) => {
      const menu = findMenu(MENU_TREE, params.id);
      return {
        code: "00000",
        data: {
          // 表单接口返回的字段（不返回 children）
          id: menu?.id ?? params.id,
          parentId: menu?.parentId ?? "0",
          name: menu?.name ?? "",
          type: menu?.type ?? "M",
          routeName: menu?.routeName ?? "",
          routePath: menu?.routePath ?? "",
          component: menu?.component ?? "",
          perm: menu?.perm ?? null,
          visible: menu?.visible ?? 1,
          sort: menu?.sort ?? 1,
          icon: menu?.icon ?? "",
          redirect: menu?.redirect ?? "",
          keepAlive: menu?.keepAlive ? 1 : null,
          params: null,
          externalUrl: menu?.externalUrl ?? null,
          generateCrudButtons: null,
          buttonPermPrefix: null,
        },
        msg: "一切ok",
      };
    },
  },

  // 修改菜单（含父级调整）
  {
    url: "menus/:id",
    method: ["PUT"],
    body({ params, body }) {
      const menu = findMenu(MENU_TREE, params.id);
      if (menu) {
        const nextParentId = String(body.parentId ?? menu.parentId);
        if (nextParentId !== menu.parentId) {
          removeMenu(MENU_TREE, menu.id);
          menu.parentId = nextParentId;
          insertMenu(menu);
        }
        Object.assign(menu, {
          name: body.name ?? menu.name,
          type: body.type ?? menu.type,
          routeName: body.routeName ?? menu.routeName,
          routePath: body.routePath ?? menu.routePath,
          component: body.component ?? menu.component,
          externalUrl: body.externalUrl ?? menu.externalUrl,
          perm: body.perm ?? menu.perm,
          visible: body.visible ?? menu.visible,
          sort: Number(body.sort ?? menu.sort),
          icon: body.icon ?? menu.icon,
          redirect: body.redirect ?? menu.redirect,
          keepAlive:
            body.keepAlive === 1 || body.keepAlive === true
              ? true
              : body.keepAlive === 0 || body.keepAlive === false
                ? null
                : menu.keepAlive,
        });
      }
      return {
        code: "00000",
        data: null,
        msg: "修改菜单" + (body.name ?? params.id) + "成功",
      };
    },
  },

  // 删除菜单（连同子菜单）
  {
    url: "menus/:id",
    method: ["DELETE"],
    body({ params }) {
      const removed = removeMenu(MENU_TREE, params.id);
      return {
        code: "00000",
        data: null,
        msg: "删除菜单" + (removed ? removed.name : params.id) + "成功",
      };
    },
  },
]);
