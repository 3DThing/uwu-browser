if ! pkg-config --exists webkitgtk-6.0; then
 export PKG_CONFIG_PATH="$PWD/target/usr/lib/pkgconfig"
 export LD_LIBRARY_PATH="$PWD/target/usr/lib"
fi
export CARGO_BUILD_JOBS=2
