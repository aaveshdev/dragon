using System.Collections.Generic;
namespace DragonRuntime {
    internal static class DragonAppInfo {
        public const string Title = "__DRAGON_APP_NAME__";
        public const int Width = 960, Height = 680;
    }
    internal static class DragonPlugins {
        public static List<IDragonPlugin> Create(PluginContext ctx) => new List<IDragonPlugin> { __DRAGON_PLUGINS__ };
    }
}
