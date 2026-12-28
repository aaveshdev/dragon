package org.dragonlang.runtime
object DragonPlugins {
    fun create(@Suppress("UNUSED_PARAMETER") ctx: PluginContext): List<DragonPlugin> = listOf(__DRAGON_PLUGINS__)
}
