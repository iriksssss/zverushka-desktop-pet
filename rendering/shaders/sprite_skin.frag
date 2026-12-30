#version 330 core

uniform sampler2D u_texture;
in vec2 v_uv;
out vec4 frag_color;

void main()
{
    // QOpenGLTexture(QImage) нормализует premultiplied QImage до straight RGBA.
    vec4 texel = texture(u_texture, v_uv);
    frag_color = vec4(texel.rgb * texel.a, texel.a);
}
