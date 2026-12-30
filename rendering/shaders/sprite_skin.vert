#version 330 core

layout(location = 0) in vec2 position;
layout(location = 1) in vec2 tex_coord;
uniform vec2 u_size;
out vec2 v_uv;

void main()
{
    v_uv = tex_coord;
    vec2 clip = vec2(position.x / u_size.x * 2.0 - 1.0,
                     1.0 - position.y / u_size.y * 2.0);
    gl_Position = vec4(clip, 0.0, 1.0);
}
