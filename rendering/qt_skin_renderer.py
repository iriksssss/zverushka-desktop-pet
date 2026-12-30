# -*- coding: utf-8 -*-
"""OpenGL skinned-mesh renderer для неизменных исходных PNG-текстур."""
from array import array
from collections import OrderedDict
from pathlib import Path

from PySide6.QtGui import QImage, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGL import (
    QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLShader, QOpenGLShaderProgram,
    QOpenGLTexture, QOpenGLVertexArrayObject,
)

from .skin_deformation import SkinDeformation


class QtSkinRenderer:
    """Деформировать сетку, сохраняя каждый тексел исходного рисунка."""

    GL_TRIANGLES = 0x0004
    GL_DEPTH_TEST = 0x0B71
    GL_BLEND = 0x0BE2
    GL_COLOR_BUFFER_BIT = 0x00004000
    GL_FLOAT = 0x1406

    def __init__(self):
        self.context = None
        self.surface = None
        self.program = None
        self.vao = None
        self.vbo = None
        self.fbo = None
        self.fbo_size = None
        self.uniforms = {}
        self.textures = OrderedDict()
        self.texture_capacity = 24
        self.disposed = False
        self._initialize()

    def _initialize(self):
        format_ = QSurfaceFormat()
        format_.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        format_.setVersion(3, 3)
        format_.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        format_.setAlphaBufferSize(8)
        self.context = QOpenGLContext()
        self.context.setFormat(format_)
        if not self.context.create():
            raise RuntimeError('Qt не смог создать OpenGL 3.3 context')
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.context.format())
        self.surface.create()
        if not self.surface.isValid() or not self.context.makeCurrent(self.surface):
            raise RuntimeError('Не удалось создать или активировать offscreen surface')
        try:
            self.program = QOpenGLShaderProgram()
            shader_dir = Path(__file__).resolve().parent / 'shaders'
            if not self.program.addShaderFromSourceFile(
                    QOpenGLShader.ShaderTypeBit.Vertex,
                    str(shader_dir / 'sprite_skin.vert')):
                raise RuntimeError('Skin vertex shader: ' + self.program.log())
            if not self.program.addShaderFromSourceFile(
                    QOpenGLShader.ShaderTypeBit.Fragment,
                    str(shader_dir / 'sprite_skin.frag')):
                raise RuntimeError('Skin fragment shader: ' + self.program.log())
            if not self.program.link():
                raise RuntimeError('Skin GLSL link: ' + self.program.log())
            self.uniforms = {name: self.program.uniformLocation(name)
                             for name in (b'u_size', b'u_texture')}
            self.vao = QOpenGLVertexArrayObject()
            self.vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            if not self.vao.create() or not self.vbo.create():
                raise RuntimeError('Не удалось создать VAO/VBO текстурного rig')
        finally:
            self.context.doneCurrent()

    def _ensure_framebuffer(self, width, height):
        if self.fbo is not None and self.fbo_size == (width, height):
            return
        if self.fbo is not None:
            self.fbo.release()
        self.fbo = QOpenGLFramebufferObject(
            width, height, QOpenGLFramebufferObject.Attachment.NoAttachment)
        self.fbo_size = (width, height)
        if not self.fbo.isValid():
            raise RuntimeError('Не удалось создать framebuffer текстурного rig')

    def _texture_for(self, source, cache_key):
        key = (int(cache_key), source.width(), source.height())
        texture = self.textures.get(key)
        if texture is not None:
            self.textures.move_to_end(key)
            return texture
        image = source.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        texture = QOpenGLTexture(image)
        texture.setMinificationFilter(QOpenGLTexture.Filter.Nearest)
        texture.setMagnificationFilter(QOpenGLTexture.Filter.Nearest)
        texture.setWrapMode(QOpenGLTexture.CoordinateDirection.DirectionS,
                            QOpenGLTexture.WrapMode.ClampToEdge)
        texture.setWrapMode(QOpenGLTexture.CoordinateDirection.DirectionT,
                            QOpenGLTexture.WrapMode.ClampToEdge)
        self.textures[key] = texture
        while len(self.textures) > self.texture_capacity:
            _, expired = self.textures.popitem(last=False)
            expired.destroy()
        return texture

    @staticmethod
    def _mesh(width, height, deformation):
        # Достаточно плотная сетка для плавной деформации без изменения рисунка.
        columns = max(10, min(28, (width + 7) // 8))
        rows = max(12, min(30, (height + 7) // 8))
        # Деформируем каждый узел один раз, а не шесть раз для смежных треугольников.
        nodes = []
        for row in range(rows + 1):
            y = height * row / rows
            xs = (width * column / columns for column in range(columns + 1))
            nodes.append(deformation.transform_row(xs, y, width, height))
        vertices = array('f')
        for row in range(rows):
            y0 = height * row / rows
            y1 = height * (row + 1) / rows
            for column in range(columns):
                x0 = width * column / columns
                x1 = width * (column + 1) / columns
                quad = ((column, row, x0, y0),
                        (column + 1, row, x1, y0),
                        (column, row + 1, x0, y1),
                        (column, row + 1, x0, y1),
                        (column + 1, row, x1, y0),
                        (column + 1, row + 1, x1, y1))
                for node_x, node_y, x, y in quad:
                    px, py = nodes[node_y][node_x]
                    vertices.extend((px, py, x / width, y / height))
        return vertices

    def render(self, source, deformation=None):
        if self.disposed:
            raise RuntimeError('Текстурный renderer уже освобождён')
        if source.isNull() or source.width() <= 0 or source.height() <= 0:
            raise ValueError('Пустая исходная PNG-текстура')
        deformation = deformation or SkinDeformation.identity()
        width, height = source.width(), source.height()
        previous_context = QOpenGLContext.currentContext()
        previous_surface = previous_context.currentSurface() if previous_context else None
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError('OpenGL context текстурного rig недоступен')
        try:
            functions = self.context.functions()
            functions.initializeOpenGLFunctions()
            self._ensure_framebuffer(width, height)
            if not self.fbo.bind():
                raise RuntimeError('Не удалось подключить framebuffer текстурного rig')
            functions.glViewport(0, 0, width, height)
            functions.glDisable(self.GL_DEPTH_TEST)
            functions.glDisable(self.GL_BLEND)
            functions.glClearColor(0.0, 0.0, 0.0, 0.0)
            functions.glClear(self.GL_COLOR_BUFFER_BIT)

            texture = self._texture_for(source, source.cacheKey())
            vertices = self._mesh(width, height, deformation)
            self.vao.bind()
            self.vbo.bind()
            self.vbo.allocate(vertices.tobytes(), len(vertices) * 4)
            if not self.program.bind():
                raise RuntimeError('Не удалось активировать текстурный GLSL')
            self.program.enableAttributeArray(0)
            self.program.setAttributeBuffer(0, self.GL_FLOAT, 0, 4, 16)
            self.program.enableAttributeArray(1)
            self.program.setAttributeBuffer(1, self.GL_FLOAT, 8, 2, 16)
            self.program.setUniformValue(self.uniforms[b'u_size'],
                                         float(width), float(height))
            self.program.setUniformValue(self.uniforms[b'u_texture'], 0)
            texture.bind(0)
            functions.glDrawArrays(self.GL_TRIANGLES, 0, len(vertices) // 4)
            texture.release(0)
            result = self.fbo.toImage()
            self.program.release()
            self.vbo.release()
            self.vao.release()
            self.fbo.release()
        finally:
            self.context.doneCurrent()
            if previous_context is not None and previous_surface is not None:
                previous_context.makeCurrent(previous_surface)
        if result.isNull():
            raise RuntimeError('Framebuffer текстурного rig вернул пустой QImage')
        return result.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def clear_cache(self):
        pass

    def dispose(self):
        if self.disposed:
            return
        self.disposed = True
        if self.context is not None and self.surface is not None:
            if self.context.makeCurrent(self.surface):
                for texture in self.textures.values():
                    texture.destroy()
                self.textures.clear()
                if self.fbo is not None:
                    self.fbo.release()
                    self.fbo = None
                if self.vbo is not None:
                    self.vbo.destroy()
                    self.vbo = None
                if self.vao is not None:
                    self.vao.destroy()
                    self.vao = None
                if self.program is not None:
                    self.program.removeAllShaders()
                    self.program = None
                self.context.doneCurrent()
        if self.surface is not None:
            self.surface.destroy()
            self.surface = None
        self.context = None
