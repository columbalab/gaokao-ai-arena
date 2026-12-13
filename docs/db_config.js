// 云端数据库直连配置（使用 Supabase 可独立轮换的前端 Publishable Key，配合 Postgres RLS 仅开放匿名 INSERT 写入）
window.GAOKAO_ARENA_DB = {
  supabaseUrl: "https://qlgjkppkkiywmhtfoxvi.supabase.co",
  supabaseAnonKey: "sb_publishable_J0cfbtaJY_NVxKxOxzoLBA_kgZ9HdZB",
  tableName: "arena_votes"
};
