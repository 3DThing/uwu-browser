#include <webkit2/webkit2.h>
#include <glib-unix.h>
#include <stdio.h>
#include <unistd.h>

static GtkStack *stack;
static GtkWidget *home, *views[5];
static WebKitWebContext *context;
static unsigned count;

static void changed(WebKitWebView *view, WebKitLoadEvent event, gpointer data) {
    if (event == WEBKIT_LOAD_FINISHED) puts("loaded");
}
static gboolean failed(WebKitWebView *v, WebKitLoadEvent e, gchar *uri, GError *err, gpointer data) {
    puts("failed");
    return TRUE;
}
static gboolean deny(WebKitWebView *v, WebKitPermissionRequest *r, gpointer data) {
    webkit_permission_request_deny(r);
    return TRUE;
}
static void terminated(WebKitWebView *v, WebKitWebProcessTerminationReason reason, gpointer data) {
    puts("terminated");
}
static gboolean command(gint fd, GIOCondition condition, gpointer data) {
    char c;
    if (read(fd,&c,1)!=1) c='q';
    if ((c=='a'||c=='p') && count<5) {
        if (!context) {
            context=webkit_web_context_new_ephemeral();
            webkit_web_context_set_sandbox_enabled(context, TRUE);
            g_assert(webkit_web_context_get_sandbox_enabled(context));
            g_assert(webkit_web_context_is_ephemeral(context));
            webkit_website_data_manager_set_persistent_credential_storage_enabled(
                webkit_web_context_get_website_data_manager(context), FALSE);
        }
        GtkWidget *v=webkit_web_view_new_with_context(context);
        views[count++]=v;
        g_signal_connect(v,"load-changed",G_CALLBACK(changed),NULL);
        g_signal_connect(v,"load-failed",G_CALLBACK(failed),NULL);
        g_signal_connect(v,"permission-request",G_CALLBACK(deny),NULL);
        g_signal_connect(v,"web-process-terminated",G_CALLBACK(terminated),NULL);
        gtk_container_add(GTK_CONTAINER(stack),v);
        gtk_widget_show(v);
        gtk_stack_set_visible_child(stack,v);
        gchar *url=g_strdup_printf("http://127.0.0.%u:8765/%s.html",count,c=='p'?"probe":"article");
        webkit_web_view_load_uri(WEBKIT_WEB_VIEW(v),url);
        g_free(url);
    } else if (c=='c') {
        gtk_stack_set_visible_child(stack,home);
        while(count) gtk_widget_destroy(views[--count]);
        g_clear_object(&context);
        puts("closed");
    } else if (c=='x' && count) {
        webkit_web_view_terminate_web_process(WEBKIT_WEB_VIEW(views[count-1]));
    } else {
        gtk_main_quit();
        return FALSE;
    }
    return TRUE;
}
int main(void) {
    setbuf(stdout,NULL);
    gtk_init(NULL,NULL);
    GtkWidget *window=gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_default_size(GTK_WINDOW(window),960,600);
    stack=GTK_STACK(gtk_stack_new());
    home=gtk_entry_new();
    gtk_widget_set_halign(home,GTK_ALIGN_CENTER);
    gtk_widget_set_valign(home,GTK_ALIGN_CENTER);
    gtk_container_add(GTK_CONTAINER(stack),home);
    gtk_container_add(GTK_CONTAINER(window),GTK_WIDGET(stack));
    g_signal_connect(window,"destroy",G_CALLBACK(gtk_main_quit),NULL);
    gtk_widget_show_all(window);
    g_unix_fd_add(0,G_IO_IN|G_IO_HUP,command,NULL);
    puts("home");
    gtk_main();
}
